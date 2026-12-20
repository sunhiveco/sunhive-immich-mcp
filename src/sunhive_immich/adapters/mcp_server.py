import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID
from weakref import WeakKeyDictionary

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ContentBlock, ImageContent, TextContent, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.discovery import catalog, summarize
from sunhive_immich.domain.dates import interval
from sunhive_immich.domain.photos import Query, Unavailable

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
Handle = Annotated[str, Field(min_length=1, max_length=64)]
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

    def query(self, text: str, favorites: bool, unfiled: bool, limit: int) -> Query:
        since, until = interval(self.start, self.end, self.relative, self.timezone)
        rest = self.model_dump(
            exclude={"people", "tags", "albums", "start", "end", "relative", "timezone"}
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


class RedactedMCP(FastMCP):
    """Keep SDK validation messages and upstream exceptions out of tool responses."""

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any]:
        try:
            return await super().call_tool(name, arguments)
        except Exception:
            # Cancellation derives from BaseException and must propagate.
            raise ValueError(
                "Request unavailable. Check inputs, capabilities and selection expiry."
            ) from None


IdentityCheck = Callable[[], Awaitable[dict[str, object]]]


def identity_server(check: IdentityCheck, inspect_key: IdentityCheck) -> FastMCP:
    app = RedactedMCP("SunHive Immich identity only", log_level="ERROR")

    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)

    @app.tool(annotations=read)
    async def whoami() -> dict[str, object]:
        """Report the configured key's grants, dates and pilot eligibility. No key input or media access."""
        return await inspect_key()

    @app.tool(annotations=read)
    async def verify_identity() -> dict[str, object]:
        """Verify v4, the configured identity and role policy and exact permission set. No media access."""
        return await check()

    return app


def server(browse: Browse) -> FastMCP:
    live = browse.scope.approved_assets is not None
    app = RedactedMCP(
        "SunHive Immich MCP (pilot)" if live else "SunHive Immich MCP (synthetic)",
        log_level="ERROR",
    )
    read = READ.model_copy(update={"openWorldHint": live})
    limit = asyncio.Semaphore(2)
    sessions: WeakKeyDictionary[object, Browse] = WeakKeyDictionary()

    def current() -> Browse:
        session = app.get_context().session
        if session not in sessions:
            sessions[session] = Browse(browse.library, browse.renderer, browse.scope)
        return sessions[session]

    @asynccontextmanager
    async def bounded() -> AsyncIterator[None]:
        try:
            async with asyncio.timeout(20), limit:
                await current().verify_session()
                yield
                await current().verify_session()
        except (Unavailable, TimeoutError):
            raise ValueError(
                "Unavailable selection, unsupported filters or expired request. Check capabilities and repeat the search."
            ) from None

    @app.tool(annotations=read)
    async def search_photos(
        text: Annotated[str, Field(max_length=200)] = "",
        favorites: bool = False,
        unfiled: bool = False,
        limit: Number = 6,
        after: Handle | None = None,
        filters: Filters | None = None,
    ) -> dict[str, object]:
        """Search allowed photos. Repeat filters with after=sheet for more. Dates require an IANA timezone. IDs match all."""
        async with bounded():
            return await current().search(
                (filters or Filters()).query(text, favorites, unfiled, limit), after
            )

    @app.tool(annotations=read)
    async def count_photos(
        text: Annotated[str, Field(max_length=200)] = "",
        favorites: bool = False,
        unfiled: bool = False,
        filters: Filters | None = None,
    ) -> dict[str, object]:
        """Count authorized matches. An incomplete count is a lower bound after four pages."""
        async with bounded():
            return await current().count((filters or Filters()).query(text, favorites, unfiled, 25))

    @app.tool(annotations=read)
    async def inspect_library(sheet: Handle, on_day: date | None = None) -> dict[str, object]:
        """Summarize this sheet only, including activity, places, stacks, duplicates and anniversaries."""
        async with bounded():
            return summarize(await current().selection(sheet), on_day)

    @app.tool(annotations=read)
    async def list_relations(
        sheet: Handle,
        category: Literal["people", "albums", "tags"],
        name: Annotated[str, Field(max_length=128)] = "",
    ) -> dict[str, object]:
        """Find visible names or an exact ID on a sheet. Ask the user about ambiguous matches."""
        async with bounded():
            rows = catalog(await current().selection(sheet), category, name)
            return {"matches": rows[:50], "truncated": len(rows) > 50, "scope": "sheet"}

    @app.tool(annotations=read)
    async def get_capabilities() -> dict[str, object]:
        """Report available capabilities. No server-wide job counts or indexing totals."""
        async with bounded():
            return {
                "source": "restricted"
                if current().scope.approved_assets is not None
                else "synthetic",
                "contract": "4.0.0",
                "features": sorted(await current().features()),
                "processing": "not authorized",
                "index_coverage": "unknown",
                "writes": False,
            }

    def picture(data: bytes) -> list[ImageContent | TextContent]:
        width, height = current().dimensions(data)
        return [
            Image(data=data, format="jpeg").to_image_content(),
            TextContent(type="text", text=f"{width} × {height} pixels"),
        ]

    @app.tool(annotations=read)
    async def get_contact_sheet(sheet: Handle) -> list[ImageContent | TextContent]:
        """Display numbered thumbnails on a nonempty selection for up to five minutes."""
        async with bounded():
            return picture(await current().image(sheet))

    @app.tool(annotations=read)
    async def get_thumbnail(sheet: Handle, number: Number) -> list[ImageContent | TextContent]:
        """Show a single thumbnail or video poster from a search page."""
        async with bounded():
            return picture(await current().image(sheet, number, thumbnail=True))

    @app.tool(annotations=read)
    async def get_preview(sheet: Handle, number: Number) -> list[ImageContent | TextContent]:
        """Show a larger rendition for a one-based selection."""
        async with bounded():
            return picture(await current().image(sheet, number))

    @app.tool(annotations=read)
    async def get_previews(
        sheet: Handle, numbers: Annotated[list[Number], Field(min_length=1, max_length=4)]
    ) -> list[ImageContent | TextContent]:
        """Inspect up to four distinct numbers in the given order, each followed by its dimensions."""
        async with bounded():
            if len(set(numbers)) != len(numbers):
                raise Unavailable
            parts = [part for n in numbers for part in picture(await current().image(sheet, n))]
            await current().selection(sheet)
            return parts

    return app
