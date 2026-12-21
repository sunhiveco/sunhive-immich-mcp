"""Projection of owned private collections, independent of the v4 response schema."""

from typing import Protocol
from uuid import UUID

from sunhive_immich.domain.collections import CatalogPage, Category, EventReport, QueueStatus


class Catalog(Protocol):
    def supports(self, category: str) -> bool: ...
    async def queues(self) -> tuple[QueueStatus, ...]: ...
    async def discover(self, value: str) -> EventReport: ...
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
    ) -> CatalogPage: ...


class LinkReceipts(Protocol):
    """Only signatures may leave the service. Never store the bearer key."""

    def remember(self, uid: UUID, signature: str) -> None: ...
    def lookup(self, uid: UUID) -> str | None: ...
    def forget(self, uid: UUID) -> None: ...
