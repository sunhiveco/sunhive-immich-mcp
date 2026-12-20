from typing import Protocol
from uuid import UUID

from sunhive_immich.domain.photos import Asset, Page, Query


class Library(Protocol):
    async def search(self, query: Query, cursor: str | None) -> Page: ...
    async def lookup(self, asset_id: UUID) -> Asset: ...
    async def rendition(self, asset_id: UUID, *, preview: bool) -> bytes: ...


class Renderer(Protocol):
    def render(self, frames: list[bytes], *, sheet: bool) -> bytes: ...
