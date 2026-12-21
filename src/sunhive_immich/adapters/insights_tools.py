"""Scoped owner reports. Register only on the reviewed writer's stdio server."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import date
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sunhive_immich.adapters.mcp.schemas import Filters, Ids, StrictNumber
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.insights import Insights

Pages = Annotated[int, Field(strict=True, ge=1, le=4)]
SearchText = Annotated[str, Field(max_length=200)]


def register_insights(
    app: FastMCP,
    current: Callable[[], Browse],
    bounded: Callable[[], AbstractAsyncContextManager[None]],
    read: ToolAnnotations,
) -> None:
    async def report(
        filters: Filters | None, text: str, favorites: bool, unfiled: bool, pages: int
    ) -> Insights:
        query = (filters or Filters()).query(text, favorites, unfiled, 25)
        return await Insights.read(current(), query, pages)

    @app.tool(annotations=read)
    async def library_overview(
        filters: Filters | None = None,
        text: SearchText = "",
        favorites: bool = False,
        unfiled: bool = False,
        pages: Pages = 4,
        on_day: date | None = None,
    ) -> dict[str, object]:
        """Summarize up to 100 matches by date, place, folder, size, stack and possible duplicates. Supply on_day for prior anniversaries. Check complete before quoting totals."""
        async with bounded():
            return (await report(filters, text, favorites, unfiled, pages)).overview(on_day)

    @app.tool(annotations=read)
    async def library_largest(
        minimum_bytes: Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)] = 0,
        limit: StrictNumber = 10,
        filters: Filters | None = None,
        text: SearchText = "",
        favorites: bool = False,
        unfiled: bool = False,
        pages: Pages = 4,
    ) -> dict[str, object]:
        """Rank assets with known size in the authorized scan. minimum_bytes is inclusive. Check complete for coverage."""
        async with bounded():
            return (await report(filters, text, favorites, unfiled, pages)).storage(
                minimum_bytes, limit
            )

    @app.tool(annotations=read)
    async def library_lookup(
        category: Literal["people", "tags", "albums"],
        name: Annotated[str, Field(max_length=128)] = "",
        filters: Filters | None = None,
        text: SearchText = "",
        favorites: bool = False,
        unfiled: bool = False,
        pages: Pages = 4,
    ) -> dict[str, object]:
        """Resolve a label or exact ID against visible assets. Counts, member IDs and date ranges cover scanned matches only."""
        async with bounded():
            return (await report(filters, text, favorites, unfiled, pages)).lookup(category, name)

    @app.tool(annotations=read)
    async def asset_lookup(asset_ids: Ids) -> dict[str, object]:
        """Open a numbered sheet for 1–12 distinct owned asset IDs in order. One unauthorized item denies the entire sheet."""
        async with bounded():
            return await current().lookup(tuple(asset_ids))
