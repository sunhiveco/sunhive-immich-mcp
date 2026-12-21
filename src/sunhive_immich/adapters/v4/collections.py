"""Immich v4 account directories and conditional collection writes.

Only one inspection survives in a task. The approval engine repeats inspection
immediately before apply. No retries after a write or an ambiguous response.
"""

from collections import Counter
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, StrictInt, TypeAdapter

from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.adapters.v4_search import request
from sunhive_immich.domain.collections import (
    CatalogItem,
    CatalogPage,
    Category,
    Event,
    QueueStatus,
    check_fields,
    expiry,
    normalized,
)
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Query, Unavailable
from sunhive_immich.domain.writes import Intent, fingerprint

Name = Annotated[str, Field(max_length=256)]
_DIRECTORY = {"albums": "album.read", "people": "person.read", "tags": "tag.read"}
_ALBUM_OPS = {
    "album_create": "album.create",
    "event_file": "album.create",
    "album_add": "albumAsset.create",
    "album_remove": "albumAsset.delete",
    "album_delete": "album.delete",
    "album_rename": "album.update",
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


class _Album(BaseModel):
    id: UUID
    albumName: Name
    assetCount: StrictInt = Field(ge=0)
    albumThumbnailAssetId: UUID | None
    description: str | None = Field(max_length=4096)
    order: Literal["asc", "desc"] | None = None
    updatedAt: AwareDatetime

    def item(self) -> CatalogItem:
        return CatalogItem(
            self.id,
            self.albumName,
            self.description or None,
            self.assetCount,
            self.order,
            self.albumThumbnailAssetId,
        )


class _Person(BaseModel):
    id: UUID
    name: Name | None
    isHidden: StrictBool
    sharedBy: list[object]
    sharedWith: list[object]
    isFavorite: StrictBool | None = None


class _Tag(BaseModel):
    id: UUID
    name: Name
    value: str = Field(max_length=1024)
    parentId: UUID | None = None


class _Event(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Name
    start: AwareDatetime
    end: AwareDatetime
    padding_minutes: int = 0
    number: int | None = None
    camera: Name = ""
    prefix: Name = ""


class _Counts(BaseModel):
    waiting: StrictInt
    active: StrictInt
    failed: StrictInt
    delayed: StrictInt
    completed: StrictInt


class _Queue(BaseModel):
    name: Literal[
        "thumbnailGeneration",
        "metadataExtraction",
        "videoConversion",
        "faceDetection",
        "facialRecognition",
        "smartSearch",
        "duplicateDetection",
        "backgroundTask",
        "storageTemplateMigration",
        "migration",
        "search",
        "sidecar",
        "library",
        "notifications",
        "backupDatabase",
        "ocr",
        "workflow",
        "integrityCheck",
        "editor",
    ]
    isPaused: StrictBool
    statistics: _Counts


class _Member(BaseModel):
    id: UUID
    ownerId: UUID
    type: Literal["IMAGE", "VIDEO"]
    visibility: Literal["timeline"]
    isOffline: StrictBool
    isArchived: StrictBool
    isTrashed: StrictBool
    updatedAt: AwareDatetime
    checksum: str = Field(min_length=1, max_length=256)


class _Result(BaseModel):
    id: UUID
    success: StrictBool


class _Link(BaseModel):
    id: UUID
    userId: UUID
    key: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,256}$", repr=False)
    type: Literal["INDIVIDUAL"]
    allowDownload: StrictBool
    allowUpload: StrictBool
    showMetadata: StrictBool
    expiresAt: AwareDatetime
    assets: list[_Member] = Field(min_length=1, max_length=25)
    album: None = None
    slug: None = None


@dataclass(frozen=True, slots=True)
class _Prepared:
    intent: Intent
    members: frozenset[UUID] = frozenset()
    title: str = ""
    cameras: tuple[tuple[str, int], ...] = ()


class Collections:
    grants = {
        **{
            action: frozenset({"album.read", "asset.read", grant})
            for action, grant in _ALBUM_OPS.items()
        },
        "share_create": frozenset(
            {"asset.read", "sharedLink.read", "sharedLink.create", "sharedLink.delete"}
        ),
        "share_revoke": frozenset({"sharedLink.read", "sharedLink.delete"}),
    }

    def __init__(self, api: Api):
        self._api = api
        self._links: dict[UUID, str] = {}
        self._prepared: ContextVar[_Prepared | None] = ContextVar("collection_change", default=None)

    def supports(self, category: str) -> bool:
        if category == "queues":
            return self._api.admin and "queue.read" in self._api.scopes
        return category in _DIRECTORY and _DIRECTORY[category] in self._api.scopes

    async def queues(self) -> tuple[QueueStatus, ...]:
        if not self.supports("queues"):
            raise Unavailable
        required = frozenset({"queue.read"})
        await self._api.require(required)
        try:
            rows = TypeAdapter(list[_Queue]).validate_python(
                await self._api.request("GET", "queues")
            )
        except ValueError:
            raise Unavailable from None
        if len({q.name for q in rows}) != len(rows):
            raise Unavailable
        await self._api.require(required)
        return tuple(QueueStatus(q.name, q.isPaused, **q.statistics.model_dump()) for q in rows)

    def _item(self, category: Category, row: object) -> CatalogItem | None:
        if category == "albums":
            if not self._api.private_album(row):
                return None
            return _Album.model_validate(row).item()
        if category == "people":
            person = _Person.model_validate(row)
            if person.isHidden or person.sharedBy or person.sharedWith:
                return None
            return CatalogItem(person.id, person.name or None, favorite=person.isFavorite)
        tag = _Tag.model_validate(row)
        return CatalogItem(tag.id, tag.name, parent=tag.parentId, hierarchy=tag.value)

    async def catalog(
        self, category: Category, *, uid: UUID | None = None, name: str = "", page: int = 1
    ) -> CatalogPage:
        if category not in _DIRECTORY or not 1 <= page <= 1000 or len(name) > 128:
            raise Unavailable
        required = frozenset({_DIRECTORY[category]})
        await self._api.require(required)
        try:
            result = await self._catalog(category, uid, name, page)
        except (IndexError, TypeError, ValueError, KeyError, AttributeError):
            raise Unavailable from None
        await self._api.require(required)
        return result

    async def _catalog(
        self, category: Category, uid: UUID | None, name: str, page: int
    ) -> CatalogPage:
        if uid is not None:
            row = await self._api.request("GET", f"{category}/{uid}")
            found = self._item(category, row)
            if found is None or found.id != uid:
                raise Unavailable
            return CatalogPage((found,), False)
        more = False
        offset = 0
        if category == "people":
            params = {"page": str(page), "size": "25", "withHidden": "false"}
            if name:
                params["name"] = name
            data = await self._api.request("GET", "people", params=params)
            rows = data["people"]
            more = data.get("hasNextPage", len(rows) == 25)
            if type(more) is not bool or len(rows) > 25:
                raise Unavailable
        else:
            rows = await self._api.request("GET", category)
            offset = (page - 1) * 25
        if not isinstance(rows, list):
            raise Unavailable
        entries = []
        seen = set()
        for row in rows:
            item = self._item(category, row)
            if item is None or normalized(name) not in normalized(
                item.hierarchy or item.name or ""
            ):
                continue
            if item.id in seen:
                raise Unavailable
            seen.add(item.id)
            entries.append(item)
        if category != "people":
            entries.sort(key=lambda r: (normalized(r.name or ""), str(r.id)))
        return CatalogPage(tuple(entries[offset : offset + 25]), more or len(entries) > offset + 25)

    def _ids(self, items: list[_Member]) -> frozenset[UUID]:
        ids = frozenset(m.id for m in items)
        if len(ids) != len(items) or any(
            m.ownerId != self._api.owner or m.isOffline or m.isArchived or m.isTrashed
            for m in items
        ):
            raise Unavailable
        return ids

    async def _album(self, uid: UUID) -> tuple[_Album, list[_Member]]:
        album = _Album.model_validate(await self._api.album(uid))
        if album.id != uid or album.assetCount > 25:
            raise Unavailable
        path, body = request(Query(albums=(uid,), limit=25), None)
        data = (await self._api.request("POST", path, body=body))["assets"]
        members = TypeAdapter(list[_Member]).validate_python(data["items"])
        ids = self._ids(members)
        if (
            data["nextCursor"] is not None
            or len(ids) != album.assetCount
            or album.albumThumbnailAssetId is not None
            and album.albumThumbnailAssetId not in ids
        ):
            raise Unavailable
        return album, sorted(members, key=lambda m: m.id)

    async def _unique(self, title: str) -> None:
        rows = await self._api.request("GET", "albums", params={"isOwned": "true"})
        if not isinstance(rows, list) or any(
            normalized(row["albumName"]) == normalized(title) for row in rows
        ):
            raise Refused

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
            if uid is None or uid not in self._links:
                raise Refused
            link_state = await self._link(uid)
            if self._signature(link_state) != self._links[uid]:
                raise Refused
            return self._links[uid], _Prepared(intent)
        selected = []
        cameras: Counter[str] = Counter()
        event = None
        if action == "event_file":
            event = Event(**_Event.model_validate_json(intent.value).model_dump())
        for aid in intent.ids:
            row = await self._api.asset(aid)
            selected.append(_Member.model_validate(row))
            if event:
                model = (row.get("exifInfo") or {}).get("model")
                if not event.includes(
                    datetime.fromisoformat(row["fileCreatedAt"]), model, row["originalFileName"]
                ):
                    raise Refused
                cameras[model or "unknown"] += 1
        if self._ids(selected) != frozenset(intent.ids):
            raise Refused
        state: dict[str, object] = {"assets": [m.model_dump(mode="json") for m in selected]}
        if action == "share_create":
            expiry(intent.value, datetime.now(UTC))
            return state, _Prepared(intent)
        if action in {"album_create", "event_file"}:
            title = event.album if event else intent.value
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
            if current & ids or len(current | ids) > 25:
                raise Refused
            current = current | ids
        elif action == "album_remove":
            if not ids <= current:
                raise Refused
            current = current - ids
        elif action in _PATCH:
            if action == "album_rename":
                await self._unique(intent.value)
            if action == "album_cover" and intent.related not in current:
                raise Refused
            if self._matches(album, intent):
                raise Refused
        return state, _Prepared(intent, current)

    @staticmethod
    def _patch(intent: Intent) -> dict[str, object]:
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
            body = {"albumName": prepared.title, "assetIds": list(map(str, intent.ids))}
            created = await self._api.request("POST", "albums", body=body)
            uid = UUID(created["id"])
        elif uid is None:
            raise Refused
        elif action == "album_delete":
            await self._delete("albums", uid)
            for member in prepared.members:
                await self._api.asset(member)
            return {"album_id": str(uid), "deleted": True, "preserved": len(prepared.members)}
        elif action in _PATCH:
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
        if action in _PATCH and not self._matches(album, intent):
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
            if uid is None or uid not in self._links:
                raise Refused
            await self._delete("shared-links", uid)
            self._links.pop(uid, None)
            return {"link_id": str(uid), "revoked": True}
        until = expiry(intent.value, datetime.now(UTC))
        body = {
            "type": "INDIVIDUAL",
            "assetIds": list(map(str, intent.ids)),
            "allowDownload": False,
            "allowUpload": False,
            "showMetadata": False,
            "expiresAt": until.isoformat().replace("+00:00", "Z"),
        }
        created = _Link.model_validate(await self._api.request("POST", "shared-links", body=body))
        link = await self._link(created.id)
        if (
            link.expiresAt != until
            or self._ids(link.assets) != frozenset(intent.ids)
            or self._signature(link) != self._signature(created)
        ):
            raise Unavailable
        self._links[link.id] = self._signature(link)
        return {
            "link_id": str(link.id),
            "expires": until.isoformat(),
            "share_path": f"/share/{link.key}",
        }
