from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


class Unavailable(Exception):
    """A safe boundary for unavailable, expired, malformed or unauthorized results."""


@dataclass(frozen=True)
class Label:
    id: UUID
    name: str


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
    albums: tuple[Label, ...] = ()
    people: tuple[Label, ...] = ()
    tags: tuple[Label, ...] = ()
    city: str | None = None
    country: str | None = None
    folder: str | None = None
    make: str | None = None
    model: str | None = None
    lens: str | None = None
    size: int | None = None
    rating: int | None = None
    stack: UUID | None = None
    duplicate: UUID | None = None
    extension: str = ""
    live_photo: UUID | None = None
    library: UUID | None = None
    state: str | None = None
    uploaded: datetime | None = None
    directory: str | None = None
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True)
class Scope:
    owner: UUID
    excluded: frozenset[UUID] = frozenset()

    allowed_albums: frozenset[UUID] = frozenset()
    excluded_albums: frozenset[UUID] = frozenset()

    approved_assets: frozenset[UUID] | None = None

    prefixes: tuple[str, ...] = ()
    include_unfiled: bool = False
    visibility: frozenset[str] = frozenset({"timeline"})
    full_folders: bool = False

    def accepts_id(self, asset_id: UUID) -> bool:
        return asset_id not in self.excluded and (
            self.approved_assets is None or asset_id in self.approved_assets
        )

    def candidate(self, item: Asset) -> bool:
        return (
            item.owner == self.owner
            and self.accepts_id(item.id)
            and item.kind in {"IMAGE", "VIDEO"}
            and item.visibility in {"timeline", "archive", "hidden"} & self.visibility
            and item.archived == (item.visibility == "archive")
            and not (item.trashed or item.offline)
        )

    def allows(self, item: Asset) -> bool:
        if self.prefixes:
            if item.albums and any(not a.name.startswith(self.prefixes) for a in item.albums):
                return False
            if not item.albums and not self.include_unfiled:
                return False
        albums = {album.id for album in item.albums}
        return (
            (not self.allowed_albums or bool(self.allowed_albums & albums))
            and not self.excluded_albums.intersection(albums)
            and self.candidate(item)
        )


@dataclass(frozen=True)
class Query:
    text: str = ""
    favorites: bool = False
    unfiled: bool = False
    limit: int = 6

    people: tuple[UUID, ...] = ()
    albums: tuple[UUID, ...] = ()
    tags: tuple[UUID, ...] = ()
    city: str | None = None
    country: str | None = None
    state: str | None = None
    make: str | None = None
    model: str | None = None
    lens: str | None = None
    folder: str | None = None
    filename: str | None = None
    description: str | None = None
    ocr: str | None = None
    kind: str | None = None
    rating: int | None = None
    library: UUID | None = None
    since: datetime | None = None
    until: datetime | None = None
    reference: UUID | None = None
    sort: str | None = None
    random: bool = False
    visibility: str = "timeline"
    date_field: str = "taken"
    sort_field: str = "taken"
    minimum_bytes: int | None = None

    def __post_init__(self) -> None:
        if (
            self.visibility not in {"timeline", "archive", "hidden", "all"}
            or self.date_field not in {"taken", "upload"}
            or self.sort_field not in {"taken", "size", "rating"}
            or self.sort_field != "taken"
            and not self.sort
        ):
            raise Unavailable
        if not 1 <= self.limit <= (50 if self.random else 100) or len(self.text) > 200:
            raise Unavailable
        if sum((bool(self.text), self.reference is not None, self.random)) > 1:
            raise Unavailable
        if self.sort and (
            self.random or self.reference or self.text or self.sort not in {"asc", "desc"}
        ):
            raise Unavailable
        if self.albums and self.unfiled:
            raise Unavailable
        if any(t is not None and t.tzinfo is None for t in (self.since, self.until)):
            raise Unavailable
        if self.since and self.until and self.since >= self.until:
            raise Unavailable


@dataclass(frozen=True)
class Page:
    items: tuple[Asset, ...]
    cursor: str | None
