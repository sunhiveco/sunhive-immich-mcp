"""Lineage, replay and capacity policy for local generated-image versions."""

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid4

from sunhive_immich.domain.limits import MAX_STEPS, PREVIEW_BYTES
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Unavailable

MAX_VERSIONS = 32
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _valid_recipes(recipes: tuple[str, ...]) -> bool:
    return (
        type(recipes) is tuple
        and 1 <= len(recipes) <= MAX_STEPS
        and all(type(r) is str and 0 < len(r) <= 8192 for r in recipes)
    )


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
            type(self.source) is not UUID
            or not self.source.int
            or type(self.original) is not str
            or not self.original
            or not _valid_recipes(self.recipes)
            or type(self.content) is not bytes
            or not 0 < len(self.content) <= PREVIEW_BYTES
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
class VersionWrite:
    id: UUID
    parent: UUID
    image: Rendition
    existing: bool


@dataclass(frozen=True, slots=True)
class History:
    source: UUID
    primary: UUID
    revision: int
    entries: tuple[Entry, ...]

    def __post_init__(self) -> None:
        if (
            not self.source.int
            or type(self.revision) is not int
            or self.revision < 0
            or len(self.entries) > MAX_VERSIONS
            or (self.revision == 0 and self.entries)
        ):
            raise Unavailable
        parents: dict[UUID, tuple[str, ...]] = {self.source: ()}
        for entry in self.entries:
            if (
                not entry.id.int
                or entry.id in parents
                or not _valid_recipes(entry.recipes)
                or parents.get(entry.parent) != entry.recipes[:-1]
                or entry.original != self.entries[0].original
                or not all(
                    type(s) is str and s for s in (entry.original, entry.created, entry.checksum)
                )
            ):
                raise Unavailable
            parents[entry.id] = entry.recipes
        if self.primary not in parents:
            raise Unavailable

    def validate_change(
        self, revision: int, primary: UUID | None, images: tuple[Rendition, ...]
    ) -> None:
        if (
            type(revision) is not int
            or revision != self.revision
            or type(images) is not tuple
            or (primary is None) == (not images)
            or len(images) > MAX_STEPS
        ):
            raise Refused
        if primary is not None:
            if primary != self.source and not any(e.id == primary for e in self.entries):
                raise Refused
            return
        if (
            not all(type(item) is Rendition for item in images)
            or len(images) != len(images[-1].recipes)
            or (self.entries and self.entries[0].original != images[-1].original)
        ):
            raise Refused
        for index, item in enumerate(images):
            if (
                item.source != self.source
                or item.recipes != images[-1].recipes[: index + 1]
                or item.original != images[-1].original
            ):
                raise Refused

    def plan(
        self, revision: int, primary: UUID | None, images: tuple[Rendition, ...], used_bytes: int
    ) -> tuple[VersionWrite, ...]:
        """Decide against the locked snapshot, including idempotent branch prefixes."""
        self.validate_change(revision, primary, images)
        if used_bytes > MAX_ARCHIVE_BYTES:
            raise Refused
        parent = self.source
        writes = []
        count = len(self.entries)
        for item in images:
            prior = next((e for e in self.entries if e.recipes == item.recipes), None)
            if prior:
                if prior.checksum != item.checksum or prior.parent != parent:
                    raise Refused
                child = prior.id
            else:
                count += 1
                used_bytes += len(item.content)
                if count > MAX_VERSIONS or used_bytes > MAX_ARCHIVE_BYTES:
                    raise Refused
                child = uuid4()
            writes.append(VersionWrite(child, parent, item, prior is not None))
            parent = child
        return tuple(writes)
