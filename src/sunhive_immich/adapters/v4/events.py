"""Decode bounded event rules and build a read-only proposal with explicit IDs."""

from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict

from sunhive_immich.adapters.v4.catalog import Directory, Member, Name
from sunhive_immich.domain.collections import Event, EventReport, normalized
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Query, Unavailable


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Name
    start: AwareDatetime | date
    end: AwareDatetime | date
    padding_minutes: int = 0
    camera: Name = ""
    make: Name = ""
    model_prefix: Name = ""
    prefix: Name = ""
    contains: Name = ""
    timezone: Name = "UTC"
    clock: Literal["capture", "local", "filename"] = "capture"
    number: int | None = None
    album_prefix: Name = ""
    auto_number: bool = False
    minimum: int = 1
    maximum: int = 9999

    def event(self) -> Event:
        options = self.model_dump()
        if type(self.start) is not type(self.end):
            raise Refused
        if not isinstance(self.start, datetime):
            try:
                zone = ZoneInfo(self.timezone)
            except (ValueError, ZoneInfoNotFoundError):
                raise Refused from None
            if self.padding_minutes:
                raise Refused
            for field in ("start", "end"):
                options[field] = datetime.combine(options[field], time.min, zone)
        return Event(**options)


def matches(event: Event, member: Member) -> bool:
    if member.fileCreatedAt is None or member.originalFileName is None:
        raise Unavailable
    exif = member.exifInfo
    return event.includes(
        member.fileCreatedAt,
        exif.model if exif else None,
        member.originalFileName,
        make=exif.make if exif else None,
        local=member.localDateTime,
    )


def number(title: str, prefix: str) -> int | None:
    suffix = title.removeprefix(prefix)
    if title.startswith(prefix) and len(suffix) > 4 and suffix[:4].isdigit() and suffix[4] == " ":
        return int(suffix[:4])
    return None


async def discover(reader: Directory, value: str) -> EventReport:
    settings = Settings.model_validate_json(value)
    event = settings.event()
    titles = await reader._owned(private_only=True)
    if event.auto_number:
        used = {number(name, event.album_prefix) for name in titles.values()}
        selected = next((n for n in range(event.minimum, event.maximum + 1) if n not in used), None)
        if selected is None:
            raise Refused
        settings = settings.model_copy(update={"number": selected, "auto_number": False})
        event = settings.event()
    padding = timedelta(minutes=event.padding_minutes, days=2 if event.clock != "capture" else 0)
    rows = await reader._scan(
        Query(since=event.start - padding, until=event.end + padding, limit=25)
    )
    chosen = []
    cameras: Counter[str] = Counter()
    candidates: dict[UUID, str] = {}
    for row in rows:
        if not matches(event, row):
            continue
        albums = await reader.memberships(row.id)
        if albums is None:
            continue
        chosen.append(row.id)
        cameras[row.exifInfo.model if row.exifInfo and row.exifInfo.model else "unknown"] += 1
        for uid, name in albums.items():
            if event.album_prefix and name.startswith(event.album_prefix):
                candidates[uid] = name
    for uid, name in titles.items():
        if normalized(name) == normalized(event.album):
            candidates[uid] = name
    return EventReport(
        event.album,
        tuple(chosen),
        tuple(cameras.items()),
        tuple(candidates.items()),
        settings.model_dump_json(),
    )
