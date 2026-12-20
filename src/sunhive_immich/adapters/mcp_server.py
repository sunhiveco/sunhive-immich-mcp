import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID
from weakref import WeakKeyDictionary

from mcp.server import NotificationOptions
from mcp.server.fastmcp import FastMCP, Image
from mcp.server.stdio import stdio_server
from mcp.types import ContentBlock, ImageContent, TextContent, ToolAnnotations
from mcp.types import Tool as MCPTool
from pydantic import BaseModel, ConfigDict, Field

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.discovery import catalog, summarize
from sunhive_immich.application.processing import Processor
from sunhive_immich.application.registry import DIAGNOSTIC, Decision, Registry
from sunhive_immich.application.versions import Versions
from sunhive_immich.domain.dates import interval
from sunhive_immich.domain.photos import Query, Unavailable
from sunhive_immich.domain.processing import EditRecipe

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
Percent = Annotated[int, Field(strict=True, ge=0, le=200)]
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
    async def auth_whoami() -> dict[str, object]:
        """Report the configured key's grants, dates and pilot eligibility. No key input or media access."""
        return await inspect_key()

    @app.tool(annotations=read)
    async def auth_verify_identity() -> dict[str, object]:
        """Verify v4, the configured identity and role policy and exact permission set. No media access."""
        return await check()

    return app


class CapabilityMCP(RedactedMCP):
    """One stdio connection. Never rely on SDK discovery caches for authorization."""

    def __init__(self, registry: Registry, invalidate: Callable[[], None]):
        self._registry = registry
        self._invalidate = invalidate
        self._last: Decision | None = None
        self._lock = asyncio.Lock()
        super().__init__("SunHive Immich MCP (capabilities)", log_level="ERROR")

    async def run_stdio_async(self) -> None:
        self._last = await self._registry.evaluate()
        options = self._mcp_server.create_initialization_options(
            notification_options=NotificationOptions(tools_changed=True)
        )
        async with stdio_server() as streams:
            await self._mcp_server.run(streams[0], streams[1], options)

    async def _refresh(self) -> Decision:
        try:
            decision = await self._registry.evaluate()
        except BaseException:
            self._invalidate()
            raise
        previous = self._last
        self._last = decision
        if previous is not None and previous != decision:
            self._invalidate()
            if previous.available != decision.available:
                await self.get_context().session.send_tool_list_changed()
        return decision

    async def list_tools(self) -> list[MCPTool]:
        async with self._lock:
            decision = await self._refresh()
            return [tool for tool in await super().list_tools() if tool.name in decision.available]

    def explain(self) -> dict[str, object]:
        if self._last is None:
            raise Unavailable
        return self._last.explain()

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any]:
        async with self._lock:
            try:
                before = await self._refresh()
                if name not in before.available:
                    raise Unavailable
                result = await super().call_tool(name, arguments)
                if name != DIAGNOSTIC and before != await self._refresh():
                    raise Unavailable
                return result
            except Exception:
                self._invalidate()
                raise ValueError("Unavailable or changed permissions. Refresh discovery.") from None
            except asyncio.CancelledError:
                self._invalidate()
                raise


def server(
    browse: Browse,
    *,
    processor: Processor | None = None,
    registry: Registry | None = None,
    extensions: Callable[..., None] | None = None,
) -> FastMCP:
    live = browse.scope.approved_assets is not None
    if extensions is not None and (live or processor is None or registry is not None):
        raise Unavailable
    read = READ.model_copy(update={"openWorldHint": live})
    limit = asyncio.Semaphore(2)
    sessions: WeakKeyDictionary[object, Browse] = WeakKeyDictionary()
    app: RedactedMCP
    if registry is not None:
        if (
            not live
            or not browse.scope.approved_assets
            or len(browse.scope.allowed_albums) != 1
            or browse.scope.owner != registry.owner
            or processor is not None
        ):
            raise Unavailable
        dynamic = CapabilityMCP(registry, sessions.clear)
        app = dynamic

        @app.tool(annotations=read)
        async def auth_capabilities() -> dict[str, object]:
            """List allowed and unavailable read tools and explain the effective restrictions."""
            return dynamic.explain()
    else:
        app = RedactedMCP(
            "SunHive Immich MCP (pilot)" if live else "SunHive Immich MCP (synthetic)",
            log_level="ERROR",
        )

    def current() -> Browse:
        session = app.get_context().session
        if session not in sessions:
            sessions[session] = Browse(browse.library, browse.renderer, browse.scope)
        return sessions[session]

    @asynccontextmanager
    async def bounded() -> AsyncIterator[None]:
        try:
            async with asyncio.timeout(20), limit:
                if registry is None:
                    await current().verify_session()
                yield
                if registry is None:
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
    async def search_count(
        text: Annotated[str, Field(max_length=200)] = "",
        favorites: bool = False,
        unfiled: bool = False,
        filters: Filters | None = None,
    ) -> dict[str, object]:
        """Count authorized matches. An incomplete count is a lower bound after four pages."""
        async with bounded():
            return await current().count((filters or Filters()).query(text, favorites, unfiled, 25))

    @app.tool(annotations=read)
    async def library_inspect(sheet: Handle, on_day: date | None = None) -> dict[str, object]:
        """Summarize this sheet only, including activity, places, stacks, duplicates and anniversaries."""
        async with bounded():
            return summarize(await current().selection(sheet), on_day)

    @app.tool(annotations=read)
    async def library_relations(
        sheet: Handle,
        category: Literal["people", "albums", "tags"],
        name: Annotated[str, Field(max_length=128)] = "",
    ) -> dict[str, object]:
        """Find visible names or an exact ID on a sheet. Ask the user about ambiguous matches."""
        async with bounded():
            rows = catalog(await current().selection(sheet), category, name)
            return {"matches": rows[:50], "truncated": len(rows) > 50, "scope": "sheet"}

    @app.tool(annotations=read)
    async def library_capabilities() -> dict[str, object]:
        """Report available capabilities. No server-wide job counts or indexing totals."""
        async with bounded():
            return {
                "source": "restricted"
                if current().scope.approved_assets is not None
                else "synthetic",
                "contract": "4.0.0",
                "features": sorted(await current().features()),
                "processing": "draft previews"
                if processor is not None and not live
                else "not authorized",
                "index_coverage": "unknown",
                "writes": extensions is not None,
            }

    def picture(data: bytes) -> list[ImageContent | TextContent]:
        width, height = current().dimensions(data)
        return [
            Image(data=data, format="jpeg").to_image_content(),
            TextContent(type="text", text=f"{width} × {height} pixels"),
        ]

    @app.tool(annotations=read)
    async def asset_contact_sheet(sheet: Handle) -> list[ImageContent | TextContent]:
        """Display numbered thumbnails on a nonempty selection for up to five minutes."""
        async with bounded():
            return picture(await current().image(sheet))

    @app.tool(annotations=read)
    async def asset_thumbnail(sheet: Handle, number: Number) -> list[ImageContent | TextContent]:
        """Show a single thumbnail or video poster from a search page."""
        async with bounded():
            return picture(await current().image(sheet, number, thumbnail=True))

    @app.tool(annotations=read)
    async def asset_preview(sheet: Handle, number: Number) -> list[ImageContent | TextContent]:
        """Show a larger rendition for a one-based selection."""
        async with bounded():
            return picture(await current().image(sheet, number))

    @app.tool(annotations=read)
    async def asset_previews(
        sheet: Handle, numbers: Annotated[list[Number], Field(min_length=1, max_length=4)]
    ) -> list[ImageContent | TextContent]:
        """Inspect up to four distinct numbers in the given order, each followed by its dimensions."""
        async with bounded():
            if len(set(numbers)) != len(numbers):
                raise Unavailable
            parts = [part for n in numbers for part in picture(await current().image(sheet, n))]
            await current().selection(sheet)
            return parts

    if processor is not None and not live:
        engine = processor
        edits: WeakKeyDictionary[Browse, Versions] = WeakKeyDictionary()

        def drafts() -> Versions:
            session = current()
            if session not in edits:
                edits[session] = Versions(engine)
            return edits[session]

        @app.tool(annotations=read)
        async def edit_preview(
            sheet: Handle,
            number: Number,
            max_edge: Annotated[int, Field(strict=True, ge=32, le=1024)] = 1024,
            brightness: Percent = 100,
            contrast: Percent = 100,
            saturation: Percent = 100,
            rotation: Literal[0, 90, 180, 270] = 0,
            parent: Handle | None = None,
            preset: Literal[
                "natural", "vivid", "monochrome", "restore", "warm", "cool"
            ] = "natural",
            warmth: Annotated[int, Field(strict=True, ge=-100, le=100)] = 0,
            shadows: Annotated[int, Field(strict=True, ge=-100, le=100)] = 0,
            highlights: Annotated[int, Field(strict=True, ge=-100, le=100)] = 0,
            sharpness: Percent = 100,
            straighten: Annotated[int, Field(strict=True, ge=-15, le=15)] = 0,
            mirror: bool = False,
            crop: tuple[int, int, int, int] = (0, 0, 100, 100),
        ) -> list[ImageContent | TextContent]:
            """Preview a session draft. Percentages default to 100. Rotation is clockwise. Optionally extend a parent draft."""
            async with bounded():
                handle, image = await drafts().preview(
                    current(),
                    sheet,
                    number,
                    EditRecipe(
                        max_edge,
                        brightness,
                        contrast,
                        saturation,
                        rotation,
                        preset=preset,
                        warmth=warmth,
                        shadows=shadows,
                        highlights=highlights,
                        sharpness=sharpness,
                        straighten=straighten,
                        mirror=mirror,
                        crop=crop,
                    ),
                    parent,
                )
                return [*picture(image), TextContent(type="text", text=f"Draft {handle}")]

        @app.tool(annotations=read)
        async def version_list(sheet: Handle, number: Number) -> dict[str, object]:
            """List draft handles, parents and recipes for this selection in this session."""
            async with bounded():
                return await drafts().history(current(), sheet, number)

        @app.tool(annotations=read)
        async def version_compare(
            sheet: Handle, number: Number, version: Handle, baseline: Handle | None = None
        ) -> list[ImageContent | TextContent]:
            """Show the baseline (default source preview), then the selected draft."""
            async with bounded():
                before, after = await drafts().compare(current(), sheet, number, version, baseline)
                return [*picture(before), *picture(after)]

        async def sources(sheet: str, numbers: list[int]) -> list[bytes]:
            if len(set(numbers)) != len(numbers):
                raise Unavailable
            return [await current().image(sheet, n) for n in numbers]

        @app.tool(annotations=read)
        async def edit_compose(
            sheet: Handle,
            numbers: Annotated[list[Number], Field(min_length=2, max_length=4)],
            mode: Literal["panorama", "collage", "fusion"] = "collage",
        ) -> list[ImageContent | TextContent]:
            """Preview a collage, horizontal panorama or exposure fusion of aligned shots."""
            async with bounded():
                output = await engine.compose(await sources(sheet, numbers), mode)
                await current().selection(sheet)
                return picture(output)

        @app.tool(annotations=read)
        async def edit_batch(
            sheet: Handle,
            numbers: Annotated[list[Number], Field(min_length=1, max_length=4)],
            preset: Literal["natural", "vivid", "monochrome", "restore", "warm", "cool"],
        ) -> list[ImageContent | TextContent]:
            """Preview the same preset on up to four distinct picks in selection order."""
            async with bounded():
                outputs = await engine.batch(
                    await sources(sheet, numbers), EditRecipe(preset=preset)
                )
                await current().selection(sheet)
                return [part for output in outputs for part in picture(output)]

        if extensions is not None:
            extensions(app, current, bounded, read, drafts)

    return app
