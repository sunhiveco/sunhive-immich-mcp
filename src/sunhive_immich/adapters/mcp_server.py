import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID
from weakref import WeakKeyDictionary

from mcp.server import NotificationOptions
from mcp.server.fastmcp import FastMCP, Image
from mcp.server.stdio import stdio_server
from mcp.types import ContentBlock, ImageContent, TextContent, ToolAnnotations
from mcp.types import Tool as MCPTool
from pydantic import Field

from sunhive_immich.adapters.mcp.schemas import Filters, Handle, Number, Percent
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.discovery import catalog, summarize
from sunhive_immich.application.processing import Processor
from sunhive_immich.application.registry import DIAGNOSTIC, Decision, Registry
from sunhive_immich.application.versions import Versions
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.processing import Composition, EditRecipe, Grid, Preset

Bounded = Callable[[], AbstractAsyncContextManager[None]]
Extensions = Callable[
    [FastMCP, Callable[[], Browse], Bounded, ToolAnnotations, Callable[[], Versions]], None
]

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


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


class WriterMCP(RedactedMCP):
    """One serialized actor. Never cache permission decisions for authorization."""

    def __init__(
        self,
        verify: Callable[[], Awaitable[None]],
        allowed: frozenset[str] | None = None,
        gates: Mapping[str, Callable[[], Awaitable[None]]] | None = None,
    ):
        self._verify = verify
        self._allowed = allowed
        self._gates = dict(gates or {})
        self._lock = asyncio.Lock()
        super().__init__("SunHive Immich (reviewed writer)", log_level="ERROR")

    async def list_tools(self) -> list[MCPTool]:
        await self._verify()
        denied = set()
        for gate in set(self._gates.values()):
            try:
                await gate()
            except Unavailable:
                denied.add(gate)
        return [
            tool
            for tool in await super().list_tools()
            if (self._allowed is None or tool.name in self._allowed)
            and self._gates.get(tool.name) not in denied
        ]

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any]:
        async with self._lock:
            try:
                await self._verify()
                if self._allowed is not None and name not in self._allowed:
                    raise Unavailable
                gate = self._gates.get(name)
                if gate is not None:
                    await gate()
                result = await super().call_tool(name, arguments)
                await self._verify()
                if gate is not None:
                    await gate()
                return result
            except Exception:
                raise ValueError(
                    "Writer unavailable. Recheck access and reconcile any pending change before retrying."
                ) from None


def server(
    browse: Browse,
    *,
    processor: Processor | None = None,
    registry: Registry | None = None,
    extensions: Extensions | None = None,
    writer_check: Callable[[], Awaitable[None]] | None = None,
    writer_tools: frozenset[str] | None = None,
    writer_gates: Mapping[str, Callable[[], Awaitable[None]]] | None = None,
    principal_bound: bool = False,
) -> FastMCP:
    live = browse.scope.approved_assets is not None or bool(browse.scope.prefixes)
    if extensions is not None and (live or processor is None or registry is not None):
        raise Unavailable
    if (writer_check is not None and extensions is None) or (
        writer_tools is not None and (writer_check is None or not writer_tools)
    ):
        raise Unavailable
    if (principal_bound and writer_tools is None) or (
        writer_gates and (writer_tools is None or not writer_gates.keys() <= writer_tools)
    ):
        raise Unavailable
    read = READ.model_copy(update={"openWorldHint": live or writer_check is not None})
    limit = asyncio.Semaphore(2)
    sessions: WeakKeyDictionary[object, Browse] = WeakKeyDictionary()
    app: RedactedMCP
    if registry is not None:
        if (
            not live
            or (
                not browse.scope.prefixes
                and (not browse.scope.approved_assets or len(browse.scope.allowed_albums) != 1)
            )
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
    elif writer_check is not None:
        app = WriterMCP(writer_check, writer_tools, writer_gates)
        app.settings.stateless_http = principal_bound
    else:
        app = RedactedMCP(
            "SunHive Immich MCP (pilot)" if live else "SunHive Immich MCP (synthetic)",
            log_level="ERROR",
        )

    def current() -> Browse:
        # The remote dispatcher creates a separate app for each OAuth subject/client pair.
        # Its bounded selections must survive hosts that open a new connection for each call.
        if principal_bound:
            return browse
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
        limit: Annotated[int, Field(ge=1, le=100)] = 6,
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
                "source": "owned library"
                if writer_check is not None
                else "restricted"
                if live
                else "synthetic",
                "contract": "4.0.0",
                "album_prefixes": list(current().scope.prefixes),
                "include_unfiled": current().scope.include_unfiled,
                "limit": 25 if live else 100,
                "visibility": sorted(current().scope.visibility),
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
    async def asset_contact_sheet(
        sheet: Handle,
        columns: Annotated[int, Field(ge=0, le=10)] = 0,
        tile_px: Annotated[int, Field(ge=100, le=400)] | None = None,
    ) -> list[ImageContent | TextContent]:
        """Display numbered thumbnails on a nonempty selection for up to five minutes."""
        async with bounded():
            if writer_check is None and not columns and tile_px is None:
                return picture(await current().image(sheet))
            items = await current().selection(sheet)
            if not 1 <= len(items) <= 50:
                raise Unavailable
            mask = sum(1 << i for i, a in enumerate(items) if a.kind == "VIDEO")
            grid = Grid(columns, tile_px or 200, mask)
            content = picture(await current().image(sheet, grid=grid))
            legend = [
                f"{i}. {a.id} {a.taken.date()} {a.kind} {a.city or ''} {', '.join(p.name for p in a.people)}"
                for i, a in enumerate(items, 1)
            ]
            return [*content, TextContent(type="text", text="\n".join(legend))]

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
            return [
                part for image in await current().images(sheet, numbers) for part in picture(image)
            ]

    if writer_check is not None:

        @app.tool(annotations=read)
        async def asset_view(
            asset_ids: Annotated[list[UUID], Field(min_length=1, max_length=20)],
            size: Literal["thumbnail", "preview"] = "preview",
        ) -> list[ImageContent | TextContent]:
            """View up to six previews or twenty thumbnails in ID order. Captions are data."""
            async with bounded():
                selection = await current().lookup(tuple(asset_ids))
                handle = str(selection["sheet"])
                frames = await current().images(
                    handle,
                    list(range(1, len(asset_ids) + 1)),
                    thumbnail=size == "thumbnail",
                    extended=True,
                )
                items = await current().selection(handle)
                content: list[ImageContent | TextContent] = []
                for frame, item in zip(frames, items, strict=True):
                    content.extend(picture(frame))
                    content.append(
                        TextContent(
                            type="text", text=f"{item.id} {item.taken.date()} {item.city or ''}"
                        )
                    )
                return content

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
            preset: Preset = "natural",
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

        @app.tool(annotations=read)
        async def edit_compose(
            sheet: Handle,
            numbers: Annotated[list[Number], Field(min_length=2, max_length=4)],
            mode: Composition = "collage",
        ) -> list[ImageContent | TextContent]:
            """Preview a collage, horizontal panorama or exposure fusion of aligned shots."""
            async with bounded():
                output = await engine.compose(await current().images(sheet, numbers), mode)
                await current().selection(sheet)
                return picture(output)

        @app.tool(annotations=read)
        async def edit_batch(
            sheet: Handle,
            numbers: Annotated[list[Number], Field(min_length=1, max_length=4)],
            preset: Preset,
        ) -> list[ImageContent | TextContent]:
            """Preview the same preset on up to four distinct picks in selection order."""
            async with bounded():
                outputs = await engine.batch(
                    await current().images(sheet, numbers), EditRecipe(preset=preset)
                )
                await current().selection(sheet)
                return [part for output in outputs for part in picture(output)]

        if extensions is not None:
            extensions(app, current, bounded, read, drafts)

    return app
