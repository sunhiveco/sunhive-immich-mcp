"""Input schemas and conversion to application queries. No session or persistence state."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from sunhive_immich.domain.dates import interval
from sunhive_immich.domain.photos import Query

Percent = Annotated[int, Field(strict=True, ge=0, le=200)]
Handle = Annotated[str, Field(min_length=1, max_length=64)]
StrictNumber = Annotated[int, Field(strict=True, ge=1, le=25)]
Number = Annotated[int, Field(ge=1, le=25)]
Text = Annotated[str, Field(min_length=1, max_length=160)]
Ids = Annotated[list[UUID], Field(max_length=12)]


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    people: Ids = Field(default_factory=list)
    albums: Ids = Field(default_factory=list)
    tags: Ids = Field(default_factory=list)
    city: Text | None = None
    country: Text | None = None
    state: Text | None = None
    make: Text | None = None
    model: Text | None = None
    lens: Text | None = None
    folder: Text | None = None
    filename: Text | None = None
    description: Text | None = None
    ocr: Text | None = None
    kind: Literal["IMAGE", "VIDEO"] | None = None
    rating: Literal[-1, 1, 2, 3, 4, 5] | None = None
    library: UUID | None = None
    start: date | None = None
    end: date | None = None
    relative: Literal["last_night", "today", "yesterday", "last_7_days", "last_30_days"] | None = (
        None
    )
    timezone: Text | None = None
    reference: UUID | None = None
    sort: Literal["asc", "desc"] | None = None
    random: bool = False
    visibility: Literal["timeline", "archive", "hidden", "all"] = "timeline"
    date_field: Literal["taken", "upload"] = "taken"
    sort_field: Literal["taken", "size", "rating"] = "taken"
    minimum_bytes: Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)] | None = None
    year: Annotated[int, Field(strict=True, ge=1, le=9998)] | None = None

    def query(self, text: str, favorites: bool, unfiled: bool, limit: int) -> Query:
        start, end = self.start, self.end
        if self.year:
            if start or end or self.relative:
                raise ValueError("Choose either a year or an interval")
            start, end = date(self.year, 1, 1), date(self.year, 12, 31)
        since, until = interval(start, end, self.relative, self.timezone)
        rest = self.model_dump(
            exclude={"year", "people", "tags", "albums", "start", "end", "relative", "timezone"}
        )
        return Query(
            text.strip(),
            favorites,
            unfiled,
            limit,
            people=tuple(self.people),
            albums=tuple(self.albums),
            tags=tuple(self.tags),
            since=since,
            until=until,
            **rest,
        )
