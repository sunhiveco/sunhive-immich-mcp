"""Immich v4 account directories and conditional collection writes.

Only one inspection survives in a task. The approval engine repeats inspection
immediately before apply. No retries after a write or an ambiguous response.
"""

from collections import Counter
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, TypeAdapter

from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.adapters.v4.catalog import Directory, Member, Name, _Album
from sunhive_immich.adapters.v4.events import Settings, discover, matches
from sunhive_immich.domain.collections import EventReport, check_fields, expiry, title
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.writes import Intent, fingerprint
from sunhive_immich.ports.catalog import LinkReceipts

_ALBUM_OPS = {
    "album_create": "album.create",
    "event_file": "album.create",
    "album_add": "albumAsset.create",
    "album_remove": "albumAsset.delete",
    "album_delete": "album.delete",
    "album_rename": "album.update",
    "album_update": "album.update",
    "album_description": "album.update",
    "album_cover": "album.update",
    "album_sort": "album.update",
}
_PATCH = {
    "album_rename": "albumName",
    "album_description": "description",
    "album_sort": "order",
    "album_cover": "albumThumbnailAssetId",
}


class _Options(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Name | None = None
    description: str | None = Field(default=None, max_length=512)
    cover: UUID | None = None
    sort: Literal["asc", "desc"] | None = None

    @classmethod
    def parse(cls, value: str, *, create: bool = False) -> "_Options":
        options = cls.model_validate_json(value)
        if not options.model_fields_set or (
            create and (not options.name or options.cover or options.sort)
        ):
            raise Refused
        if options.name is not None:
            title(options.name)
        if options.description and not options.description.isprintable():
            raise Refused
        if any(getattr(options, k) is None for k in options.model_fields_set - {"description"}):
            raise Refused
        return options


class _Result(BaseModel):
    id: UUID
    success: StrictBool


class _Sharing(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expires: str
    description: Name | None = None


def _link_settings(value: str) -> tuple[datetime, str | None]:
    options = (
        _Sharing.model_validate_json(value) if value.startswith("{") else _Sharing(expires=value)
    )
    if options.description and not options.description.isprintable():
        raise Refused
    return expiry(options.expires, datetime.now(UTC)), options.description or None


class _Link(BaseModel):
    description: Name | None = None
    id: UUID
    userId: UUID
    key: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,256}$", repr=False)
    type: Literal["INDIVIDUAL"]
    allowDownload: StrictBool
    allowUpload: StrictBool
    showMetadata: StrictBool
    expiresAt: AwareDatetime
    assets: list[Member] = Field(min_length=1, max_length=25)
    album: None = None
    slug: None = None


@dataclass(frozen=True, slots=True)
class _Prepared:
    intent: Intent
    members: frozenset[UUID] = frozenset()
    title: str = ""
    cameras: tuple[tuple[str, int], ...] = ()


class Collections(Directory):
    grants = {
        **{
            action: frozenset({"album.read", "asset.read", grant})
            for action, grant in _ALBUM_OPS.items()
        },
        "share_create": frozenset(
            {
                "asset.read",
                "album.read",
                "sharedLink.read",
                "sharedLink.create",
                "sharedLink.delete",
            }
        ),
        "share_revoke": frozenset({"sharedLink.read", "sharedLink.delete"}),
    }

    def __init__(
        self,
        api: Api,
        *,
        receipts: LinkReceipts | None = None,
        share_prefix: str | None = None,
        hidden_people: bool = False,
    ):
        super().__init__(api, hidden_people=hidden_people)
        if share_prefix is not None and not share_prefix.strip():
            raise Refused
        self._prefix = share_prefix
        self._receipts = receipts
        self._links: dict[UUID, str] = {}
        self._prepared: ContextVar[_Prepared | None] = ContextVar("collection_change", default=None)

    async def discover(self, value: str) -> EventReport:
        required = frozenset({"album.read", "asset.read"})
        await self._api.require(required)
        try:
            report = await discover(self, value)
        except (Refused, ValueError, TypeError, OverflowError, AttributeError, KeyError):
            raise Unavailable from None
        await self._api.require(required)
        return report

    def _known(self, uid: UUID) -> str | None:
        return self._links.get(uid) or (self._receipts.lookup(uid) if self._receipts else None)

    async def inspect(self, intent: Intent) -> str:
        self._prepared.set(None)
        if intent.action not in self.grants:
            raise Refused
        try:
            check_fields(intent)
            state, prepared = await self._inspect(intent)
            snapshot = fingerprint(state)
        except (ValueError, OverflowError, KeyError, TypeError, AttributeError, Unavailable):
            raise Refused from None
        self._prepared.set(prepared)
        return snapshot

    async def _inspect(self, intent: Intent) -> tuple[object, _Prepared]:
        action = intent.action
        uid = intent.target
        if action == "share_revoke":
            if uid is None:
                raise Refused
            signature = self._known(uid)
            if not signature or self._signature(await self._link(uid)) != signature:
                raise Refused
            return signature, _Prepared(intent)
        selected = []
        cameras: Counter[str] = Counter()
        event = None
        if action == "event_file":
            event = Settings.model_validate_json(intent.value).event()
            if event.auto_number:
                raise Refused
        observed = []
        for aid in intent.ids:
            row = await self._api.asset(aid)
            selected.append(Member.model_validate(row))
            if event or action == "share_create":
                memberships = await self.memberships(aid)
                if memberships is None:
                    raise Refused
                observed.append(memberships)
                if (
                    action == "share_create"
                    and self._prefix is not None
                    and not any(n.startswith(self._prefix) for n in memberships.values())
                ):
                    raise Refused
                if (
                    event
                    and event.album_prefix
                    and any(n.startswith(event.album_prefix) for n in memberships.values())
                ):
                    raise Refused
            if event:
                model = (row.get("exifInfo") or {}).get("model")
                if not matches(event, selected[-1]):
                    raise Refused
                cameras[model or "unknown"] += 1
        if self._ids(selected) != frozenset(intent.ids):
            raise Refused
        state: dict[str, object] = {
            "assets": [m.model_dump(mode="json") for m in selected],
            "memberships": [sorted((str(i), n) for i, n in r.items()) for r in observed],
        }
        if action == "share_create":
            _link_settings(intent.value)
            return state, _Prepared(intent)
        if action in {"album_create", "event_file"}:
            title = event.album if event else intent.value
            if not event and title.startswith("{"):
                title = _Options.parse(title, create=True).name or ""
            await self._unique(title)
            return state, _Prepared(intent, frozenset(intent.ids), title, tuple(cameras.items()))
        if uid is None:
            raise Refused
        album, members = await self._album(uid)
        current = self._ids(members)
        state["album"] = album.model_dump(mode="json")
        state["members"] = [m.model_dump(mode="json") for m in members]
        ids = frozenset(intent.ids)
        if action == "album_add":
            if current & ids or len(current | ids) > 10000:
                raise Refused
            current = current | ids
        elif action == "album_remove":
            if not ids <= current:
                raise Refused
            current = current - ids
        elif action in _PATCH or action == "album_update":
            fields = self._patch(intent)
            if "albumName" in fields:
                await self._unique(str(fields["albumName"]), uid)
            if (
                "albumThumbnailAssetId" in fields
                and UUID(str(fields["albumThumbnailAssetId"])) not in current
            ):
                raise Refused
            if self._matches(album, intent):
                raise Refused
        return state, _Prepared(intent, current)

    @staticmethod
    def _patch(intent: Intent) -> dict[str, object]:
        if intent.action == "album_update":
            options = _Options.parse(intent.value)
            names = {
                "name": "albumName",
                "cover": "albumThumbnailAssetId",
                "sort": "order",
                "description": "description",
            }
            return {
                names[k]: v or None
                for k, v in options.model_dump(mode="json", exclude_unset=True).items()
            }
        return {
            _PATCH[intent.action]: str(intent.related) if intent.related else intent.value or None
        }

    def _matches(self, album: _Album, intent: Intent) -> bool:
        actual = album.model_dump(mode="json")
        return all((actual[k] or None) == v for k, v in self._patch(intent).items())

    async def apply(self, intent: Intent) -> dict[str, object]:
        prepared = self._prepared.get()
        self._prepared.set(None)
        if prepared is None or prepared.intent != intent:
            raise Refused
        await self._api.authorize_management()
        try:
            if intent.action.startswith("share_"):
                return await self._share(intent)
            return await self._write_album(prepared)
        except (ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError):
            raise Unavailable from None

    async def _write_album(self, prepared: _Prepared) -> dict[str, object]:
        intent = prepared.intent
        uid = intent.target
        action = intent.action
        if action in {"album_create", "event_file"}:
            body: dict[str, object] = {
                "albumName": prepared.title,
                "assetIds": list(map(str, intent.ids)),
            }
            if action == "album_create" and intent.value.startswith("{"):
                body["description"] = _Options.parse(intent.value, create=True).description or None
            created = await self._api.request("POST", "albums", body=body)
            uid = UUID(created["id"])
        elif uid is None:
            raise Refused
        elif action == "album_delete":
            await self._delete("albums", uid)
            for member in prepared.members:
                await self._api.asset(member)
            return {"album_id": str(uid), "deleted": True, "preserved": len(prepared.members)}
        elif action in _PATCH or action == "album_update":
            response = await self._api.request("PATCH", f"albums/{uid}", body=self._patch(intent))
            if response["id"] != str(uid):
                raise Unavailable
        elif action in {"album_add", "album_remove"}:
            method = "PUT" if action == "album_add" else "DELETE"
            data = await self._api.request(
                method, f"albums/{uid}/assets", body={"ids": list(map(str, intent.ids))}
            )
            results = TypeAdapter(list[_Result]).validate_python(data)
            if (
                len(results) != len(intent.ids)
                or {r.id for r in results} != set(intent.ids)
                or not all(r.success for r in results)
            ):
                raise Unavailable
        else:
            raise Refused
        album, members = await self._album(uid)
        if (
            self._ids(members) != prepared.members
            or prepared.title
            and album.albumName != prepared.title
        ):
            raise Unavailable
        if (
            action == "album_create"
            and intent.value.startswith("{")
            and (album.description or None) != body["description"]
        ):
            raise Unavailable
        if (action in _PATCH or action == "album_update") and not self._matches(album, intent):
            raise Unavailable
        if action == "album_remove":
            for removed in intent.ids:
                await self._api.asset(removed)
        result: dict[str, object] = {"album_id": str(uid), "count": len(members)}
        if action == "event_file":
            result["by_camera"] = dict(prepared.cameras)
        return result

    async def _delete(self, category: str, uid: UUID) -> None:
        await self._api.request("DELETE", f"{category}/{uid}")
        if await self._api.request("GET", category, params={"id": str(uid)}) != []:
            raise Unavailable

    def _signature(self, link: _Link) -> str:
        if link.allowDownload or link.allowUpload or link.showMetadata:
            raise Unavailable
        return fingerprint(
            (
                str(link.id),
                str(link.userId),
                link.expiresAt.isoformat(),
                link.key,
                link.description,
                sorted(map(str, self._ids(link.assets))),
            )
        )

    async def _link(self, uid: UUID) -> _Link:
        link = _Link.model_validate(await self._api.request("GET", f"shared-links/{uid}"))
        if link.userId != self._api.owner or link.id != uid:
            raise Unavailable
        return link

    async def _share(self, intent: Intent) -> dict[str, object]:
        if intent.action == "share_revoke":
            uid = intent.target
            if uid is None or not self._known(uid):
                raise Refused
            await self._delete("shared-links", uid)
            if self._receipts:
                self._receipts.forget(uid)
            self._links.pop(uid, None)
            return {"link_id": str(uid), "revoked": True}
        until, description = _link_settings(intent.value)
        body: dict[str, object] = {
            "type": "INDIVIDUAL",
            "assetIds": list(map(str, intent.ids)),
            "allowDownload": False,
            "allowUpload": False,
            "showMetadata": False,
            "expiresAt": until.isoformat().replace("+00:00", "Z"),
        }
        if description:
            body["description"] = description
        created = _Link.model_validate(await self._api.request("POST", "shared-links", body=body))
        link = await self._link(created.id)
        if (
            link.expiresAt != until
            or (link.description or None) != description
            or self._ids(link.assets) != frozenset(intent.ids)
            or self._signature(link) != self._signature(created)
        ):
            raise Unavailable
        self._links[link.id] = self._signature(link)
        if self._receipts:
            self._receipts.remember(link.id, self._links[link.id])
        return {
            "link_id": str(link.id),
            "expires": until.isoformat(),
            "share_path": f"/share/{link.key}",
        }
