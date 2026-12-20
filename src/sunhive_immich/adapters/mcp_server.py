import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ToolAnnotations
from pydantic import Field

from sunhive_immich.application.browse import Browse
from sunhive_immich.domain.photos import Query, Unavailable

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
Handle = Annotated[str, Field(min_length=1, max_length=64)]


def server(browse: Browse) -> FastMCP:
    app = FastMCP("SunHive Immich MCP (synthetic)", log_level="ERROR")
    limit = asyncio.Semaphore(2)

    @asynccontextmanager
    async def bounded() -> AsyncIterator[None]:
        try:
            async with asyncio.timeout(15), limit:
                yield
        except (Unavailable, TimeoutError):
            raise ValueError("Selection unavailable. Repeat the search.") from None

    @app.tool(annotations=READ)
    async def search_photos(
        text: Annotated[str, Field(max_length=200)] = "",
        favorites: bool = False,
        unfiled: bool = False,
        limit: Annotated[int, Field(ge=1, le=25)] = 6,
        after: Handle | None = None,
    ) -> dict[str, object]:
        """Search synthetic scenes. Try sunset or beach. For more, repeat filters with after=sheet."""
        async with bounded():
            return await browse.search(Query(text.strip(), favorites, unfiled, limit), after)

    @app.tool(annotations=READ)
    async def get_contact_sheet(sheet: Handle) -> Image:
        """Show numbered thumbnails for a nonempty search page, valid for five minutes."""
        async with bounded():
            return Image(data=await browse.image(sheet), format="jpeg")

    @app.tool(annotations=READ)
    async def get_preview(sheet: Handle, number: Annotated[int, Field(ge=1, le=25)]) -> Image:
        """Show a larger rendition for a one-based number on this sheet."""
        async with bounded():
            return Image(data=await browse.image(sheet, number), format="jpeg")

    return app
