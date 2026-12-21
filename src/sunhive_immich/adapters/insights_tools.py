"""Scoped owner reports. Register only on the reviewed writer's stdio server."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import date
from math import ceil
from typing import Annotated, Literal
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sunhive_immich.adapters.mcp.schemas import Filters, Handle, Text
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.insights import Insights

Pages = Annotated[int, Field(strict=True, ge=1, le=4)]
Limit = Annotated[int, Field(strict=True, ge=1, le=100)]
SearchText = Annotated[str, Field(max_length=200)]


def register_insights(
    app: FastMCP,
    current: Callable[[], Browse],
    bounded: Callable[[], AbstractAsyncContextManager[None]],
    read: ToolAnnotations,
) -> None:
    async def report(
        filters: Filters | None,
        text: str,
        favorites: bool,
        unfiled: bool,
        pages: int,
        after: str | None,
    ) -> Insights:
        query = (filters or Filters()).query(text, favorites, unfiled, 25)
        return await Insights.read(current(), query, pages, after)

    @app.tool(annotations=read)
    async def library_overview(
        filters: Filters | None = None,
        text: SearchText = "",
        favorites: bool = False,
        unfiled: bool = False,
        pages: Pages = 4,
        after: Handle | None = None,
        on_day: date | None = None,
        include_lists: bool = False,
    ) -> dict[str, object]:
        """Summarize up to 100 matches by date, place, folder, size, stack and possible duplicates. Supply on_day for prior anniversaries. Check complete before quoting totals."""
        async with bounded():
            return (await report(filters, text, favorites, unfiled, pages, after)).overview(
                on_day, include_lists
            )

    @app.tool(annotations=read)
    async def library_largest(
        minimum_bytes: Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)] = 0,
        limit: Limit = 10,
        min_size_mb: Annotated[float, Field(ge=0, le=9_000_000_000, allow_inf_nan=False)] = 0,
        media_type: Literal["IMAGE", "VIDEO"] | None = None,
        filters: Filters | None = None,
        text: SearchText = "",
        favorites: bool = False,
        unfiled: bool = False,
        pages: Pages = 4,
        after: Handle | None = None,
    ) -> dict[str, object]:
        """Rank assets with known size in the authorized scan. minimum_bytes is inclusive. Check complete for coverage."""
        async with bounded():
            selected = filters or Filters()
            if media_type:
                if selected.kind and media_type != selected.kind:
                    raise ValueError("Conflicting media types")
                selected = selected.model_copy(update={"kind": media_type})
            query = selected.query(text, favorites, unfiled, 25)
            return await Insights.ranked(
                current(),
                query,
                pages,
                max(minimum_bytes, ceil(min_size_mb * 1_000_000)),
                limit,
                after,
            )

    @app.tool(annotations=read)
    async def library_activity(
        start: date | None = None,
        end: date | None = None,
        date_field: Literal["taken", "upload"] = "taken",
        timezone: Text = "UTC",
        pages: Pages = 4,
        after: Handle | None = None,
    ) -> dict[str, object]:
        """Count capture or upload activity in an inclusive local range. Default 365 days. Use daily buckets through 62 days and monthly beyond."""
        async with bounded():
            first, last = Insights.period(start, end, timezone)
            selected = Filters(start=first, end=last, timezone=timezone, date_field=date_field)
            scan = await report(selected, "", False, False, pages, after)
            return scan.activity(date_field, timezone, first, last)

    @app.tool(annotations=read)
    async def library_places(
        level: Literal["city", "state", "country"] = "city",
        filters: Filters | None = None,
        favorites: bool = False,
        search: SearchText = "",
        limit: Limit = 25,
        pages: Pages = 4,
        after: Handle | None = None,
    ) -> dict[str, object]:
        """Group owned assets by city, state or country. Use filters.country, filters.year or filters.start/end and filters.timezone to narrow results."""
        async with bounded():
            scan = await report(filters, "", favorites, False, pages, after)
            return scan.groups(level, search, limit)

    @app.tool(annotations=read)
    async def library_folders(
        contains: SearchText = "",
        limit: Limit = 25,
        filters: Filters | None = None,
        pages: Pages = 4,
        after: Handle | None = None,
    ) -> dict[str, object]:
        """Find parent folders by substring. Shows only directory names unless full paths were explicitly enabled."""
        async with bounded():
            scan = await report(filters, "", False, False, pages, after)
            return scan.groups("folder", contains, limit)

    @app.tool(annotations=read)
    async def library_lookup(
        category: Literal["people", "tags", "albums"],
        name: Annotated[str, Field(max_length=128)] = "",
        filters: Filters | None = None,
        text: SearchText = "",
        favorites: bool = False,
        unfiled: bool = False,
        pages: Pages = 4,
        after: Handle | None = None,
    ) -> dict[str, object]:
        """Resolve a label or exact ID against visible assets. Counts, member IDs and date ranges cover scanned matches only."""
        async with bounded():
            return (await report(filters, text, favorites, unfiled, pages, after)).lookup(
                category, name
            )

    @app.tool(annotations=read)
    async def asset_lookup(
        asset_ids: Annotated[list[UUID], Field(min_length=1, max_length=50)],
    ) -> dict[str, object]:
        """Open a numbered sheet for 1–50 distinct owned asset IDs in order. One unauthorized item denies the entire sheet."""
        async with bounded():
            return await current().lookup(tuple(asset_ids))
