"""Prepare exact v4 requests at inspection. Only the reviewed writer dispatches them."""

from contextvars import ContextVar
from datetime import datetime
from uuid import UUID

from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.adapters.v4.metadata_groups import (
    Request,
    Row,
    matches,
    person_request,
    record,
    stack_request,
    tag_request,
    verify_person,
    verify_stack,
    verify_tag,
)
from sunhive_immich.domain import metadata as rules
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.writes import Intent, fingerprint

_EDITS = {
    "favorite",
    "rating",
    "caption",
    "append_caption",
    "archive",
    "unarchive",
    "location",
    "capture_time",
    "shift_seconds",
}
_TAGS = {
    "create_tag": "tag.create",
    "rename_tag": "tag.update",
    "delete_tag": "tag.delete",
    "tag_color": "tag.update",
    "tag": "tag.asset",
    "untag": "tag.asset",
}
_PEOPLE = {
    "rename_person",
    "favorite_person",
    "hide_person",
    "person_birthday",
    "person_color",
    "merge_people",
}
_STACKS = {
    "stack": "stack.create",
    "unstack": "stack.delete",
    "stack_primary": "stack.update",
    "stack_remove": "stack.update",
}


def _edit(i: Intent, asset: Row) -> Row:
    match i.action:
        case "favorite":
            return {"isFavorite": rules.boolean(i.value)}
        case "rating":
            return {"rating": rules.rating(i.value)}
        case "caption" | "append_caption":
            previous = ""
            if i.action == "append_caption":
                old = record(asset.get("exifInfo"))["description"]
                if old is not None and not isinstance(old, str):
                    raise Refused
                previous = old or ""
            return {"description": rules.caption(i.value, previous) or None}
        case "location":
            lat, lon = rules.coordinates(i.value)
            return {"latitude": lat, "longitude": lon}
        case "archive" | "unarchive":
            return {"visibility": "archive" if i.action == "archive" else "timeline"}
        case "capture_time" | "shift_seconds":
            prior = (
                datetime.fromisoformat(asset["fileCreatedAt"])
                if i.action == "shift_seconds"
                else None
            )
            when = rules.capture(i.value, prior)
            if when.microsecond % 1000:
                raise Refused
            return {"dateTimeOriginal": when.isoformat(timespec="milliseconds")}
        case _:
            raise Refused


def _verify_edit(row: Row, body: Row) -> None:
    if "visibility" in body or "isFavorite" in body:
        matches(row, body)
    elif "dateTimeOriginal" in body:
        if datetime.fromisoformat(row["fileCreatedAt"]) != datetime.fromisoformat(
            body["dateTimeOriginal"]
        ):
            raise Refused
    else:
        exif = record(row.get("exifInfo"))
        if "latitude" in body:
            for key in ("latitude", "longitude"):
                if (
                    type(exif.get(key)) not in (float, int)
                    or not abs(exif[key] - body[key]) <= 0.000001
                ):
                    raise Refused
        elif body == {"description": None} and exif.get("description") == "":
            return
        else:
            matches(exif, body)


async def _asset_request(api: Api, i: Intent) -> Request:
    if i.action in _EDITS and i.target is not None:
        row = await api.asset(i.target)
        return Request("PATCH", f"assets/{i.target}", _edit(i, row), row)
    assets = [await api.asset(uid, trashed=i.action == "restore") for uid in i.ids]
    ids = list(map(str, i.ids))
    if i.action == "reprocess":
        name = rules.job(i.value)
        if name == "transcode-video" and any(a["type"] != "VIDEO" for a in assets):
            raise Refused
        return Request("POST", "assets/jobs", {"assetIds": ids, "name": name}, assets)
    if any(a.get("livePhotoVideoId") or a.get("stack") or a.get("libraryId") for a in assets):
        raise Refused
    if i.action == "restore":
        return Request("POST", "trash/restore/assets", {"ids": ids}, assets)
    if i.action == "trash":
        enabled = record(await api.request("GET", "server/features"))["trash"]
        days = record(await api.request("GET", "server/config"))["trashDays"]
        rules.retention(enabled, days)
        return Request("DELETE", "assets", {"ids": ids, "force": False}, [assets, days])
    raise Refused


async def _verify_asset(api: Api, i: Intent, request: Request, result: object) -> Row:
    if i.action in _EDITS and i.target:
        record(result, i.target)
        _verify_edit(await api.asset(i.target), request.body or {})
        return {"asset_id": str(i.target), "verified": True}
    if i.action == "restore":
        if type(record(result).get("count")) is not int:
            raise Refused
    elif result is not None:
        raise Refused
    if i.action == "reprocess":
        return {"queued": len(i.ids)}
    for uid in i.ids:
        await api.asset(uid, trashed=i.action == "trash")
    return {"verified": len(i.ids)}


class Metadata:
    grants: dict[str, frozenset[str]] = {
        **{a: frozenset({"asset.read", "album.read", "asset.update"}) for a in _EDITS},
        **{
            a: frozenset({"asset.read", "album.read", "asset.delete"}) for a in ("trash", "restore")
        },
        "reprocess": frozenset({"asset.read", "album.read", "job.create"}),
        **{
            a: frozenset(
                {"tag.read", grant}
                | ({"asset.read", "album.read"} if grant == "tag.asset" else set())
            )
            for a, grant in _TAGS.items()
        },
        **{
            a: frozenset(
                {"person.read", "person.merge" if a == "merge_people" else "person.update"}
            )
            for a in _PEOPLE
        },
        **{
            a: frozenset({"asset.read", "album.read", "stack.read", grant})
            for a, grant in _STACKS.items()
        },
    }

    def __init__(self, api: Api) -> None:
        self.api = api
        self._prepared: ContextVar[tuple[Intent, Request] | None] = ContextVar(
            "metadata_request", default=None
        )

    async def inspect(self, intent: Intent) -> str:
        self._prepared.set(None)
        i = intent
        ids = (*i.ids, i.target, i.related)
        if i.action not in self.grants or any(
            uid is not None and (not isinstance(uid, UUID) or uid.version != 4) for uid in ids
        ):
            raise Refused
        rules.arguments(
            i.action,
            target=i.target is not None,
            count=len(i.ids),
            related=i.related is not None,
            value=i.value,
        )
        try:
            memberships: list[str] = []
            if "album.read" in self.grants[i.action]:
                assets = (i.target,) if i.action in _EDITS else i.ids
                for uid in assets:
                    albums = await self.api.request("GET", "albums", params={"assetId": str(uid)})
                    if not isinstance(albums, list) or not all(
                        self.api.private_album(a) for a in albums
                    ):
                        raise Refused
                    memberships.append(fingerprint(albums))
            if i.action in _TAGS:
                request = await tag_request(self.api, i)
            elif i.action in _PEOPLE:
                request = await person_request(self.api, i)
            elif i.action in _STACKS:
                request = await stack_request(self.api, i)
            else:
                request = await _asset_request(self.api, i)
            digest = fingerprint(
                [
                    str(self.api.owner),
                    request.method,
                    request.path,
                    request.body,
                    request.snapshot,
                    memberships,
                ]
            )
        except (KeyError, AttributeError, ValueError, TypeError, OverflowError):
            raise Refused from None
        self._prepared.set((i, Request(request.method, request.path, request.body, None)))
        return digest

    async def apply(self, intent: Intent) -> dict[str, object]:
        # Never reread a caption and compute a *different* append after review.
        prepared = self._prepared.get()
        self._prepared.set(None)
        if prepared is None or prepared[0] != intent:
            raise Refused
        i, request = prepared
        try:
            result = await self.api.request(request.method, request.path, body=request.body)
            if i.action in _TAGS:
                return await verify_tag(self.api, i, request, result)
            if i.action in _PEOPLE:
                return await verify_person(self.api, i, request, result)
            if i.action in _STACKS:
                return await verify_stack(self.api, i, request, result)
            return await _verify_asset(self.api, i, request, result)
        except (Refused, KeyError, AttributeError, ValueError, TypeError, OverflowError):
            # Once dispatched, mismatches or failed read-back are ambiguous.
            raise Unavailable from None
