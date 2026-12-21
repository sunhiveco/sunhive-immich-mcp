"""Account-wide statistics and explicitly requested metadata. IDs still require selection checks."""

from dataclasses import dataclass
from datetime import date
from typing import Protocol
from uuid import UUID

from sunhive_immich.domain.photos import Query


@dataclass(frozen=True, slots=True)
class Group:
    id: UUID
    members: tuple[UUID, ...]
    keep: tuple[UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class PrivateDetails:
    filename: str
    exif: dict[str, str | float | int | None]
    ocr: tuple[str, ...]
    metadata: tuple[dict[str, object], ...]


class Reports(Protocol):
    async def timeline(
        self,
        *,
        person: UUID | None,
        album: UUID | None,
        tag: UUID | None,
        favorites: bool,
        visibility: str,
    ) -> dict[date, int]: ...
    async def total(self, query: Query) -> int: ...
    async def memories(self, on_day: date, page: int) -> tuple[Group, ...]: ...
    async def groups(self, *, duplicates: bool, stack: UUID | None) -> tuple[Group, ...]: ...
    async def private(self, uid: UUID, *, ocr: bool, metadata: bool) -> PrivateDetails: ...
    async def face(self, uid: UUID) -> bytes: ...
    async def version(self) -> str: ...
