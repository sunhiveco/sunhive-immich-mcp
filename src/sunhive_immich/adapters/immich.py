"""The v4 read surface. Only the synthetic transport is wired by the executable."""

import json
from datetime import datetime
from uuid import UUID

import httpx
from pydantic import BaseModel, Field, StrictBool, ValidationError

from sunhive_immich.domain.photos import Asset, Page, Query, Unavailable


class _Row(BaseModel):
    id: UUID
    ownerId: UUID
    fileCreatedAt: datetime
    type: str
    visibility: str
    isArchived: StrictBool
    isTrashed: StrictBool
    isOffline: StrictBool
    isFavorite: StrictBool

    def asset(self) -> Asset:
        return Asset(
            self.id,
            self.ownerId,
            self.fileCreatedAt,
            self.type,
            self.visibility,
            self.isArchived,
            self.isTrashed,
            self.isOffline,
            self.isFavorite,
        )


class _Results(BaseModel):
    items: list[_Row] = Field(max_length=25)
    nextCursor: str | None = Field(min_length=1, max_length=4096)


class _Envelope(BaseModel):
    assets: _Results


class Immich:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def _read(
        self,
        path: str,
        *,
        body: dict[str, object] | None = None,
        image: bool = False,
        limit: int = 512_000,
    ) -> bytes:
        try:
            async with self.client.stream(
                "POST" if body else "GET", path, json=body, follow_redirects=False
            ) as response:
                media = response.headers.get("content-type", "").split(";")[0]
                allowed = (
                    {"image/jpeg", "image/png", "image/webp"} if image else {"application/json"}
                )
                if response.status_code != 200 or media not in allowed:
                    raise Unavailable
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > limit:
                        raise Unavailable
                    data.extend(chunk)
                return bytes(data)
        except httpx.HTTPError:
            raise Unavailable from None

    async def check(self) -> None:
        try:
            version = json.loads(await self._read("server/version"))
            if version.get("major") != 4:
                raise Unavailable
        except (ValueError, AttributeError):
            raise Unavailable from None

    async def search(self, query: Query, cursor: str | None) -> Page:
        filters: dict[str, object] = {"visibility": {"eq": "timeline"}, "isOffline": {"eq": False}}
        if query.unfiled:
            filters["hasAlbums"] = {"eq": False}
        if query.favorites:
            filters["isFavorite"] = {"eq": True}
        body: dict[str, object] = {
            "filter": filters,
            "size": query.limit,
            "withDeleted": False,
            "withExif": False,
        }
        if cursor:
            body["cursor"] = cursor
        endpoint = "search/metadata"
        if query.text:
            endpoint = "search/smart"
            body["query"] = query.text
        try:
            result = _Envelope.model_validate_json(await self._read(endpoint, body=body)).assets
        except ValidationError:
            raise Unavailable from None
        if len(result.items) > query.limit:
            raise Unavailable
        return Page(tuple(row.asset() for row in result.items), result.nextCursor)

    async def lookup(self, asset_id: UUID) -> Asset:
        try:
            return _Row.model_validate_json(await self._read(f"assets/{asset_id}")).asset()
        except ValidationError:
            raise Unavailable from None

    async def rendition(self, asset_id: UUID, *, preview: bool) -> bytes:
        size = "preview" if preview else "thumbnail"
        return await self._read(
            f"assets/{asset_id}/thumbnail?size={size}",
            image=True,
            limit=4_000_000 if preview else 300_000,
        )
