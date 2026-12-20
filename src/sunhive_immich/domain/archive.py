"""Records for the local, generated-image version archive."""

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from sunhive_immich.domain.photos import Unavailable


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class Rendition:
    source: UUID
    original: str
    content: bytes
    recipes: tuple[str, ...]

    @property
    def checksum(self) -> str:
        return digest(self.content)

    def __post_init__(self) -> None:
        if (
            not self.source.int
            or not 1 <= len(self.recipes) <= 4
            or not 0 < len(self.content) <= 1_500_000
        ):
            raise Unavailable


@dataclass(frozen=True, slots=True)
class Entry:
    id: UUID
    parent: UUID
    original: str
    checksum: str
    recipes: tuple[str, ...]
    created: str


@dataclass(frozen=True, slots=True)
class History:
    source: UUID
    primary: UUID
    revision: int
    entries: tuple[Entry, ...]
