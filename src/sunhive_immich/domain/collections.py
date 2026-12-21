"""Value policies for reviewed album operations and short-lived public links."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from unicodedata import normalize
from uuid import UUID

from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.writes import Intent

Category = Literal["albums", "people", "tags"]


@dataclass(frozen=True, slots=True)
class CatalogItem:
    id: UUID
    name: str | None
    description: str | None = None
    count: int | None = None
    order: str | None = None
    cover: UUID | None = None
    favorite: bool | None = None
    parent: UUID | None = None
    hierarchy: str | None = None


@dataclass(frozen=True, slots=True)
class CatalogPage:
    items: tuple[CatalogItem, ...]
    more: bool


def normalized(title: str) -> str:
    return normalize("NFKC", title.strip()).casefold()


def title(value: str) -> str:
    if not value or value != value.strip() or not value.isprintable() or len(value) > 100:
        raise Refused
    return value


def check_fields(intent: Intent) -> None:
    """Reject ignored arguments so every approved field has one meaning."""
    action = intent.action
    if (intent.target is not None) != (
        action not in {"album_create", "event_file", "share_create"}
    ):
        raise Refused
    if (intent.related is not None) != (action == "album_cover"):
        raise Refused
    if action != "album_create" and bool(intent.ids) != (
        action in {"album_add", "album_remove", "event_file", "share_create"}
    ):
        raise Refused
    if action in {"album_create", "album_rename"}:
        title(intent.value)
    elif action == "album_description":
        if len(intent.value) > 512 or (intent.value and not intent.value.isprintable()):
            raise Refused
    elif action == "album_sort":
        if intent.value not in {"asc", "desc"}:
            raise Refused
    elif action in {"event_file", "share_create"}:
        if not intent.value:
            raise Refused
    elif intent.value:
        raise Refused


def expiry(value: str, now: datetime) -> datetime:
    try:
        until = datetime.fromisoformat(value)
        if (
            until.utcoffset() is None
            or until.microsecond
            or not now < until <= now + timedelta(days=7)
        ):
            raise Refused
        return until.astimezone(UTC)
    except (ValueError, OverflowError):
        raise Refused from None


@dataclass(frozen=True, slots=True)
class Event:
    name: str
    start: datetime
    end: datetime
    padding_minutes: int = 0
    camera: str = ""
    prefix: str = ""
    number: int | None = None

    def __post_init__(self) -> None:
        if (
            self.start.utcoffset() is None
            or self.end.utcoffset() is None
            or not timedelta(0) < self.end - self.start <= timedelta(days=31)
            or not 0 <= self.padding_minutes <= 180
            or (self.number is not None and not 1 <= self.number <= 9999)
            or not self.camera
            and not self.prefix
        ):
            raise Refused
        title(self.name)
        title(self.album)

    @property
    def album(self) -> str:
        return self.name if self.number is None else f"{self.number:04d} {self.name}"

    def includes(self, taken: datetime, model: str | None, filename: str) -> bool:
        padding = timedelta(minutes=self.padding_minutes)
        return (
            self.start - padding <= taken < self.end + padding
            and (not self.camera or self.camera == model)
            and filename.startswith(self.prefix)
        )


@dataclass(frozen=True, slots=True)
class QueueStatus:
    name: str
    paused: bool
    waiting: int
    active: int
    failed: int
    delayed: int
    completed: int
