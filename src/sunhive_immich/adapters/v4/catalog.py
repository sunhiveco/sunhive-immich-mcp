"""Private directory and verified, cursor-paged collection membership."""

from collections import Counter
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, StrictBool, StrictInt, TypeAdapter

from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.adapters.v4_search import request
from sunhive_immich.domain.collections import (
    CatalogItem,
    CatalogPage,
    Category,
    QueueStatus,
    normalized,
)
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Query, Unavailable

Name = Annotated[str, Field(max_length=256)]
_DIRECTORY = {"albums": "album.read", "people": "person.read", "tags": "tag.read"}


class _Album(BaseModel):
    id: UUID
    albumName: Name
    assetCount: StrictInt = Field(ge=0)
    albumThumbnailAssetId: UUID | None
    description: str | None = Field(max_length=4096)
    order: Literal["asc", "desc"] | None = None
    updatedAt: AwareDatetime
    createdAt: AwareDatetime | None = None
    startDate: AwareDatetime | None = None
    endDate: AwareDatetime | None = None

    def item(self) -> CatalogItem:
        return CatalogItem(
            self.id,
            self.albumName,
            self.description or None,
            self.assetCount,
            self.order,
            self.albumThumbnailAssetId,
            created=self.createdAt.isoformat() if self.createdAt else None,
            start=self.startDate.isoformat() if self.startDate else None,
            end=self.endDate.isoformat() if self.endDate else None,
            owner_only=True,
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


class _Exif(BaseModel):
    make: Name | None = None
    model: Name | None = None
    city: Name | None = None
    country: Name | None = None


class Member(BaseModel):
    fileCreatedAt: AwareDatetime | None = None
    localDateTime: datetime | None = None
    originalFileName: str | None = Field(default=None, max_length=1024)
    exifInfo: _Exif | None = None
    id: UUID
    ownerId: UUID
    type: Literal["IMAGE", "VIDEO"]
    visibility: Literal["timeline"]
    isOffline: StrictBool
    isArchived: StrictBool
    isTrashed: StrictBool
    updatedAt: AwareDatetime
    checksum: str = Field(min_length=1, max_length=256)


class Directory:
    def __init__(self, api: Api, *, hidden_people: bool = False):
        self._api = api
        self._hidden_people = hidden_people

    def supports(self, category: str) -> bool:
        if category == "events":
            return {"asset.read", "album.read"} <= self._api.scopes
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

    def _item(
        self, category: Category, row: object, include_hidden: bool = False
    ) -> CatalogItem | None:
        if category == "albums":
            if not self._api.private_album(row):
                return None
            return _Album.model_validate(row).item()
        if category == "people":
            person = _Person.model_validate(row)
            if (person.isHidden and not include_hidden) or person.sharedBy or person.sharedWith:
                return None
            return CatalogItem(
                person.id, person.name or None, favorite=person.isFavorite, hidden=person.isHidden
            )
        tag = _Tag.model_validate(row)
        return CatalogItem(tag.id, tag.name, parent=tag.parentId, hierarchy=tag.value)

    async def catalog(
        self,
        category: Category,
        *,
        uid: UUID | None = None,
        name: str = "",
        page: int = 1,
        sort: str = "name",
        with_count: bool = False,
        include_hidden: bool = False,
        include_assets: int = 0,
    ) -> CatalogPage:
        if category not in _DIRECTORY or not 1 <= page <= 1000 or len(name) > 128:
            raise Unavailable
        if include_hidden and (category != "people" or uid or not self._hidden_people):
            raise Unavailable
        if include_assets and (
            category != "albums" or uid is None or not 1 <= include_assets <= 100
        ):
            raise Unavailable
        if (
            sort == "count"
            and category != "people"
            or sort in {"newest", "size"}
            and category != "albums"
            or with_count
            and category != "people"
            or sort not in {"name", "count", "newest", "size"}
        ):
            raise Unavailable
        required = frozenset({_DIRECTORY[category]})
        if category == "people" and (with_count or sort == "count"):
            required = required | {"person.statistics"}
        if include_assets:
            required = required | {"asset.read"}
        await self._api.require(required)
        try:
            result = await self._catalog(
                category, uid, name, page, sort, with_count, include_hidden, include_assets
            )
        except (IndexError, TypeError, ValueError, KeyError, AttributeError):
            raise Unavailable from None
        await self._api.require(required)
        return result

    async def _count(self, row: CatalogItem) -> CatalogItem:
        value = (await self._api.request("GET", f"people/{row.id}/statistics"))["assets"]
        if type(value) is not int or value < 0:
            raise Unavailable
        return replace(row, count=value)

    async def _catalog(
        self,
        category: Category,
        uid: UUID | None,
        name: str,
        page: int,
        sort: str,
        with_count: bool,
        include_hidden: bool,
        include_assets: int,
    ) -> CatalogPage:
        if uid:
            found: CatalogItem | None
            if include_assets:
                album, members = await self._album(uid)
                places = Counter(m.exifInfo.city for m in members if m.exifInfo and m.exifInfo.city)
                start = (page - 1) * include_assets
                found = replace(
                    album.item(),
                    members=tuple(m.id for m in members[start : start + include_assets]),
                    more_members=len(members) > start + include_assets,
                    places=tuple(places.most_common(10)),
                )
            else:
                row = await self._api.request("GET", f"{category}/{uid}")
                found = self._item(category, row)
            if found is None or found.id != uid:
                raise Unavailable
            if with_count and category == "people":
                found = await self._count(found)
            return CatalogPage((found,), False)
        entries: list[CatalogItem] = []
        seen: set[UUID] = set()
        for chunk in range(1, 101):
            if category == "people":
                params = {
                    "page": str(chunk),
                    "size": "250",
                    "withHidden": str(include_hidden).lower(),
                }
                if name:
                    params["name"] = name
                data = await self._api.request("GET", "people", params=params)
                rows = data["people"]
                more = data.get("hasNextPage", len(rows) == 250)
                if type(more) is not bool or len(rows) > 250 or more and not rows:
                    raise Unavailable
            else:
                rows = await self._api.request("GET", category, limit=16_000_000)
                more = False
            if not isinstance(rows, list):
                raise Unavailable
            for row in rows:
                item = self._item(category, row, include_hidden)
                if item is None or normalized(name) not in normalized(
                    item.hierarchy or item.name or ""
                ):
                    continue
                if item.id in seen:
                    raise Unavailable
                seen.add(item.id)
                entries.append(item)
            if not more:
                break
        else:
            raise Unavailable
        entries.sort(key=lambda r: (normalized(r.name or ""), str(r.id)))
        if sort == "count":
            entries = [await self._count(i) for i in entries]
        if sort in {"size", "count"}:
            entries.sort(key=lambda r: r.count or 0, reverse=True)
        elif sort == "newest":
            entries.sort(key=lambda r: r.created or "", reverse=True)
        offset = (page - 1) * 25
        items = entries[offset : offset + 25]
        if category == "people" and with_count and sort != "count":
            items = [await self._count(i) for i in items]
        return CatalogPage(tuple(items), len(entries) > offset + 25)

    def _ids(self, items: list[Member]) -> frozenset[UUID]:
        ids = frozenset(m.id for m in items)
        if len(ids) != len(items) or any(
            m.ownerId != self._api.owner or m.isOffline or m.isArchived or m.isTrashed
            for m in items
        ):
            raise Unavailable
        return ids

    async def _scan(self, query: Query) -> list[Member]:
        cursor = None
        seen: set[str] = set()
        members: list[Member] = []
        for _ in range(400):
            path, body = request(query, cursor)
            body["withExif"] = True
            data = (await self._api.request("POST", path, body=body))["assets"]
            rows = TypeAdapter(list[Member]).validate_python(data["items"])
            if len(rows) > query.limit:
                raise Unavailable
            members.extend(rows)
            cursor = data["nextCursor"]
            if cursor is None:
                self._ids(members)
                return members
            if (
                type(cursor) is not str
                or not 1 <= len(cursor) <= 4096
                or cursor in seen
                or not rows
            ):
                raise Unavailable
            seen.add(cursor)
        raise Unavailable

    async def _album(self, uid: UUID) -> tuple[_Album, list[Member]]:
        album = _Album.model_validate(await self._api.album(uid))
        members = await self._scan(Query(albums=(uid,), limit=25))
        if (
            album.id != uid
            or len(members) != album.assetCount
            or album.albumThumbnailAssetId
            and album.albumThumbnailAssetId not in {m.id for m in members}
        ):
            raise Unavailable
        return album, sorted(members, key=lambda m: m.id)

    async def _owned(self, *, private_only: bool = False) -> dict[UUID, str]:
        rows = await self._api.request(
            "GET", "albums", params={"isOwned": "true"}, limit=16_000_000
        )
        if not isinstance(rows, list):
            raise Unavailable
        if private_only:
            rows = [row for row in rows if self._api.private_album(row)]
        result = {UUID(r["id"]): r["albumName"] for r in rows}
        if len(result) != len(rows):
            raise Unavailable
        return result

    async def _unique(self, title: str, ignore: UUID | None = None) -> None:
        if any(
            normalized(name) == normalized(title)
            for uid, name in (await self._owned()).items()
            if uid != ignore
        ):
            raise Refused

    async def memberships(self, uid: UUID) -> dict[UUID, str] | None:
        rows = await self._api.request("GET", "albums", params={"assetId": str(uid)})
        if not isinstance(rows, list) or not all(self._api.private_album(r) for r in rows):
            return None
        return {UUID(row["id"]): row["albumName"] for row in rows}
