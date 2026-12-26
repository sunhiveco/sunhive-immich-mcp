"""Prepare exact v4 requests at inspection. Only the reviewed writer dispatches them."""

import json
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

_EDITS = rules.ASSET_FIELDS | {"update_metadata"}
_TAGS = {
    "tag_paths": "tag.create",
    "tag_many": "tag.asset",
    "untag_many": "tag.asset",
    "create_tag": "tag.create",
    "rename_tag": "tag.update",
    "delete_tag": "tag.delete",
    "tag_color": "tag.update",
    "tag": "tag.asset",
    "untag": "tag.asset",
}
_PEOPLE = {
    "person_face",
    "reassign_face",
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
        case "update_metadata":
            body: Row = {}
            for action, value in rules.changes(i.value).items():
                body.update(_edit(Intent(action, i.target, value=value), asset))
            return body
        case "timezone":
            return {"timeZone": rules.zone(i.value)}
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
    for key, value in body.items():
        if key in {"visibility", "isFavorite"}:
            matches(row, {key: value})
        elif key == "dateTimeOriginal":
            if datetime.fromisoformat(row["fileCreatedAt"]) != datetime.fromisoformat(value):
                raise Refused
        else:
            exif = record(row.get("exifInfo"))
            if key in {"latitude", "longitude"}:
                if (
                    type(exif.get(key)) not in (float, int)
                    or not abs(exif[key] - value) <= 0.000001
                ):
                    raise Refused
            elif not (key == "description" and value is None and exif.get(key) == ""):
                matches(exif, {key: value})


def _inverse(i: Intent, asset: Row) -> Intent | None:
    """Only offer reversal if the exact prior values fit a supported request."""
    fields = rules.changes(i.value) if i.action == "update_metadata" else {i.action: i.value}
    restore: dict[str, str] = {}
    try:
        for key in fields:
            if key == "favorite" and type(asset.get("isFavorite")) is bool:
                restore[key] = "true" if asset["isFavorite"] else "false"
            elif key in {"archive", "unarchive"}:
                restore["archive" if asset["visibility"] == "archive" else "unarchive"] = ""
            elif key in {"append_caption", "caption"}:
                caption = asset["exifInfo"]["description"]
                restore["caption"] = rules.caption("" if caption is None else caption)
            elif key == "rating":
                rating = asset["exifInfo"]["rating"]
                restore[key] = "clear" if rating is None else str(rating)
            elif key in {"capture_time", "shift_seconds"}:
                restore["capture_time"] = rules.capture(asset["fileCreatedAt"]).isoformat()
            elif key == "timezone":
                restore[key] = rules.zone(asset["exifInfo"]["timeZone"])
            elif key == "location":
                exif = asset["exifInfo"]
                restore[key] = f"{exif['latitude']},{exif['longitude']}"
            else:
                return None
        if i.action == "update_metadata":
            inverse = Intent(i.action, i.target, value=json.dumps(restore, sort_keys=True))
        else:
            name, value = next(iter(restore.items()))
            inverse = Intent(name, i.target, value=value)
        if _edit(inverse, asset) == _edit(i, asset):
            return None
        return inverse
    except (Refused, KeyError, ValueError, TypeError, AttributeError):
        return None


async def _asset_request(api: Api, i: Intent) -> Request:
    if i.action in _EDITS and i.target is not None:
        row = await api.asset(i.target)
        fields = _edit(i, row)
        if "timeZone" in fields:
            return Request("PATCH", "assets", {"ids": [str(i.target)], **fields}, row)
        return Request("PATCH", f"assets/{i.target}", fields, row)
    ids = list(map(str, i.ids))
    if i.action == "reprocess":
        name = rules.job(i.value)
        revisions: list[str] = []
        for uid in i.ids:
            asset = await api.asset(uid)
            if name == "transcode-video" and asset["type"] != "VIDEO":
                raise Refused
            revisions.append(fingerprint(asset))
        return Request("POST", "assets/jobs", {"assetIds": ids, "name": name}, revisions)
    assets = [await api.asset(uid, trashed=i.action == "restore") for uid in i.ids]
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


async def _verify_asset(
    api: Api, i: Intent, request: Request, result: object, revision: ContextVar[str | None]
) -> Row:
    if i.action in _EDITS and i.target:
        fields = dict(request.body or {})
        if request.path == "assets":
            if result is not None or fields.pop("ids") != [str(i.target)]:
                raise Refused
        else:
            record(result, i.target)
        verified = await api.asset(i.target)
        _verify_edit(verified, fields)
        revision.set(fingerprint(verified))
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
                {
                    "person.read",
                    "person.merge"
                    if a == "merge_people"
                    else "person.reassign"
                    if a == "reassign_face"
                    else "person.update",
                }
                | (
                    {"asset.read", "album.read", "face.read"}
                    if a in {"person_face", "reassign_face"}
                    else set()
                )
                | ({"person.statistics"} if a == "merge_people" else set())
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
        self._inverse: ContextVar[Intent | None] = ContextVar("metadata_inverse", default=None)
        self._revision: ContextVar[str | None] = ContextVar("metadata_revision", default=None)
        self._prepared: ContextVar[tuple[Intent, Request] | None] = ContextVar(
            "metadata_request", default=None
        )

    def inverse(self, intent: Intent) -> Intent | None:
        prepared = self._prepared.get()
        if prepared is None or prepared[0] != intent:
            raise Refused
        return self._inverse.get()

    def asset_revision(self) -> str | None:
        return self._revision.get()

    async def inspect(self, intent: Intent) -> str:
        self._inverse.set(None)
        self._revision.set(None)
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
            if i.action in _EDITS:
                row = record(request.snapshot, i.target)
                self._revision.set(fingerprint(row))
                self._inverse.set(_inverse(i, row))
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
        self._prepared.set(
            (i, Request(request.method, request.path, request.body, None, request.check))
        )
        return digest

    async def apply(self, intent: Intent) -> dict[str, object]:
        # Never reread a caption and compute a *different* append after review.
        prepared = self._prepared.get()
        self._prepared.set(None)
        if prepared is None or prepared[0] != intent:
            raise Refused
        i, request = prepared
        self._inverse.set(None)
        self._revision.set(None)
        await self.api.authorize_management()
        try:
            result = await self.api.request(request.method, request.path, body=request.body)
            if i.action in _TAGS:
                return await verify_tag(self.api, i, request, result)
            if i.action in _PEOPLE:
                return await verify_person(self.api, i, request, result)
            if i.action in _STACKS:
                return await verify_stack(self.api, i, request, result)
            return await _verify_asset(self.api, i, request, result, self._revision)
        except (Refused, KeyError, AttributeError, ValueError, TypeError, OverflowError):
            # Once dispatched, mismatches or failed read-back are ambiguous.
            raise Unavailable from None
