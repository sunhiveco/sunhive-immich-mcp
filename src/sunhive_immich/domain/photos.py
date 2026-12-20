from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


class Unavailable(Exception):
    """A safe boundary for unavailable, expired, malformed or unauthorized results."""


@dataclass(frozen=True)
class Asset:
    id: UUID
    owner: UUID
    taken: datetime
    kind: str
    visibility: str
    archived: bool
    trashed: bool
    offline: bool
    favorite: bool


@dataclass(frozen=True)
class Scope:
    owner: UUID
    excluded: frozenset[UUID] = frozenset()

    def allows(self, item: Asset) -> bool:
        return (
            item.owner == self.owner
            and item.id not in self.excluded
            and item.kind in {"IMAGE", "VIDEO"}
            and item.visibility == "timeline"
            and not (item.archived or item.trashed or item.offline)
        )


@dataclass(frozen=True)
class Query:
    text: str = ""
    favorites: bool = False
    unfiled: bool = False
    limit: int = 6

    def __post_init__(self) -> None:
        if not 1 <= self.limit <= 25 or len(self.text) > 200:
            raise Unavailable


@dataclass(frozen=True)
class Page:
    items: tuple[Asset, ...]
    cursor: str | None
