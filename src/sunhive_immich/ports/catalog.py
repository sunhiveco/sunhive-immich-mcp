"""Projection of owned private collections, independent of the v4 response schema."""

from typing import Protocol
from uuid import UUID

from sunhive_immich.domain.collections import CatalogPage, Category, QueueStatus


class Catalog(Protocol):
    def supports(self, category: str) -> bool: ...
    async def queues(self) -> tuple[QueueStatus, ...]: ...
    async def catalog(
        self, category: Category, *, uid: UUID | None = None, name: str = "", page: int = 1
    ) -> CatalogPage: ...
