"""Validate v4 reporting responses before projecting them to application contracts."""

from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field, StrictInt, TypeAdapter

from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.adapters.v4_search import request
from sunhive_immich.domain.photos import Query, Unavailable
from sunhive_immich.ports.reports import Group, PrivateDetails


class _Id(BaseModel):
    id: UUID


class _Group(BaseModel):
    assets: list[_Id]


class _Duplicate(_Group):
    duplicateId: UUID
    suggestedKeepAssetIds: list[UUID]


class _Stack(_Group):
    id: UUID
    primaryAssetId: UUID


class _Memory(_Group):
    id: UUID
    ownerId: UUID
    deletedAt: str | None = None


class _Bucket(BaseModel):
    timeBucket: date
    count: StrictInt = Field(ge=0)


class _Ocr(BaseModel):
    assetId: UUID
    text: str = Field(max_length=4096)


class _Metadata(BaseModel):
    key: str = Field(max_length=512)
    value: dict[str, object]


class AccountReports:
    def __init__(self, api: Api):
        self.api = api

    async def version(self) -> str:
        data = await self.api.request("GET", "server/version")
        parts = [data[k] for k in ("major", "minor", "patch")]
        if parts[0] != 4 or any(type(i) is not int or i < 0 for i in parts):
            raise Unavailable
        return ".".join(map(str, parts))

    async def timeline(
        self,
        *,
        person: UUID | None,
        album: UUID | None,
        tag: UUID | None,
        favorites: bool,
        visibility: str,
    ) -> dict[date, int]:
        await self.api.require(frozenset({"asset.read"}))
        params = {
            "userId": str(self.api.owner),
            "visibility": visibility,
            "withPartners": "false",
            "withStacked": "true",
            "isTrashed": "false",
        }
        for k, v in (("personId", person), ("albumId", album), ("tagId", tag)):
            if v:
                params[k] = str(v)
        if favorites:
            params["isFavorite"] = "true"
        data = await self.api.request("GET", "timeline/buckets", params=params)
        rows = TypeAdapter(list[_Bucket]).validate_python(data)
        result = {r.timeBucket: r.count for r in rows}
        if len(rows) != len(result):
            raise Unavailable
        return result

    async def total(self, query: Query) -> int:
        await self.api.require(frozenset({"asset.statistics"}))
        if query.folder or query.text or query.reference or query.random or query.sort:
            raise Unavailable
        _, body = request(query, None)
        result = await self.api.request(
            "POST", "search/statistics", body={"filter": body["filter"]}
        )
        total = result["total"]
        if type(total) is not int or total < 0:
            raise Unavailable
        return total

    async def memories(self, on_day: date, page: int) -> tuple[Group, ...]:
        await self.api.require(frozenset({"memory.read"}))
        rows = await self.api.request(
            "GET",
            "memories",
            params={
                "for": on_day.isoformat(),
                "isTrashed": "false",
                "page": str(page),
                "size": "10",
            },
            limit=16_000_000,
        )
        memories = TypeAdapter(list[_Memory]).validate_python(rows)
        if any(m.ownerId != self.api.owner or m.deletedAt is not None for m in memories):
            raise Unavailable
        return tuple(Group(m.id, tuple(a.id for a in m.assets)) for m in memories)

    async def groups(self, *, duplicates: bool, stack: UUID | None) -> tuple[Group, ...]:
        if duplicates:
            await self.api.require(frozenset({"duplicate.read"}))
            raw = await self.api.request("GET", "duplicates", limit=32_000_000)
            groups = TypeAdapter(list[_Duplicate]).validate_python(raw)
            return tuple(
                Group(g.duplicateId, tuple(a.id for a in g.assets), tuple(g.suggestedKeepAssetIds))
                for g in groups
            )
        await self.api.require(frozenset({"stack.read"}))
        raw = await self.api.request(
            "GET", f"stacks/{stack}" if stack else "stacks", limit=32_000_000
        )
        stacks = TypeAdapter(list[_Stack]).validate_python([raw] if stack else raw)
        if stack and stacks[0].id != stack:
            raise Unavailable
        return tuple(
            Group(s.id, tuple(a.id for a in s.assets), (s.primaryAssetId,)) for s in stacks
        )

    async def private(self, uid: UUID, *, ocr: bool, metadata: bool) -> PrivateDetails:
        await self.api.require(frozenset({"asset.read"}))
        path = f"assets/{uid}"
        row = await self.api.request("GET", path)
        if row["id"] != str(uid) or row["ownerId"] != str(self.api.owner):
            raise Unavailable
        fields = TypeAdapter(dict[str, str | int | float | None]).validate_python(
            row.get("exifInfo") or {}
        )
        blocks = (
            TypeAdapter(list[_Ocr]).validate_python(
                await self.api.request("GET", path + "/ocr", limit=256000)
            )
            if ocr
            else []
        )
        if any(b.assetId != uid for b in blocks):
            raise Unavailable
        values = (
            TypeAdapter(list[_Metadata]).validate_python(
                await self.api.request("GET", path + "/metadata", limit=64000)
            )
            if metadata
            else []
        )
        return PrivateDetails(
            row["originalFileName"],
            fields,
            tuple(b.text for b in blocks),
            tuple(v.model_dump() for v in values),
        )

    async def face(self, uid: UUID) -> bytes:
        await self.api.require(frozenset({"person.read"}))
        return await self.api.download(f"people/{uid}/thumbnail", limit=300000)
