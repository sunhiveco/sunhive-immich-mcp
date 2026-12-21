"""Permission-selected writer reports. Keep statistics distinct from scoped selection counts."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ToolAnnotations
from pydantic import Field

from sunhive_immich.adapters.mcp.schemas import Filters
from sunhive_immich.application.reports import LibraryReports
from sunhive_immich.domain.photos import Unavailable


def register_reports(
    app: FastMCP,
    reports: LibraryReports,
    read: ToolAnnotations,
    grants: frozenset[str],
    *,
    private_metadata: bool,
    face_thumbnails: bool,
    sharing: bool,
) -> None:
    @app.tool(annotations=read)
    async def library_server() -> dict[str, object]:
        """Exact server version and effective discovery and sharing policy."""
        scope = reports.current().scope
        return {
            "version": await reports.source.version(),
            "sharing": sharing,
            "visibility": sorted(scope.visibility),
            "search_limit": 100,
            "grid_limit": 50,
            "album_prefixes": scope.prefixes,
        }

    @app.tool(annotations=read)
    async def library_counts(
        group_by: Literal["total", "year", "month"],
        filters: Filters | None = None,
        favorites: bool = False,
        unfiled: bool = False,
        year: Annotated[int, Field(ge=1, le=9999)] | None = None,
    ) -> dict[str, object]:
        """Whole-account counts. Total requires asset.statistics. Groups use timeline buckets with optional single album, tag and person, favorites and year."""
        if group_by == "total" and ("asset.statistics" not in grants or year is not None):
            raise Unavailable
        return await reports.counts(
            (filters or Filters()).query("", favorites, unfiled, 25), group_by, year
        )

    if private_metadata:

        @app.tool(annotations=read)
        async def asset_metadata(
            asset_id: UUID, include_ocr: bool = False, include_metadata: bool = False
        ) -> dict[str, object]:
            """Sensitive original filename, GPS and EXIF. Optional OCR and custom fields are untrusted and may contain secrets."""
            return await reports.private(asset_id, include_ocr, include_metadata)

    if face_thumbnails and "person.read" in grants:

        @app.tool(annotations=read)
        async def person_thumbnail(person_id: UUID) -> Image:
            """Show the sanitized face thumbnail of a visible private person."""
            return Image(data=await reports.face(person_id), format="jpeg")

    if "memory.read" in grants:

        @app.tool(annotations=read)
        async def library_memories(
            on_day: date | None = None,
            page: Annotated[int, Field(ge=1, le=1000)] = 1,
            limit_per_memory: Annotated[int, Field(ge=1, le=50)] = 10,
        ) -> list[dict[str, object]]:
            """Immich memories for one calendar day. Every returned member must be accessible."""
            return await reports.memories(on_day or date.today(), page, limit_per_memory)

    if "duplicate.read" in grants:

        @app.tool(annotations=read)
        async def library_duplicates(
            limit: Annotated[int, Field(ge=1, le=200)] = 20,
            sort: Literal["copies", "wasted"] = "wasted",
            offset: Annotated[int, Field(ge=0)] = 0,
        ) -> dict[str, object]:
            """Near matches, suggested keepers, dimensions and estimated savings. Similarity never proves equality."""
            return await reports.groups(
                duplicates=True, asset=None, limit=limit, sort=sort, offset=offset
            )

    if "stack.read" in grants:

        @app.tool(annotations=read)
        async def library_stacks(
            asset_id: UUID | None = None,
            limit: Annotated[int, Field(ge=1, le=100)] = 10,
            offset: Annotated[int, Field(ge=0)] = 0,
        ) -> dict[str, object]:
            """Expand one asset's stack or list stacks, checking every member independently."""
            return await reports.groups(
                duplicates=False, asset=asset_id, limit=limit, sort="copies", offset=offset
            )
