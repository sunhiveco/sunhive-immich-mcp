"""Map trusted host attachment arguments and inline comparison images to gallery operations."""

from base64 import b64encode
from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.types import ImageContent, TextContent, ToolAnnotations
from pydantic import BaseModel, Field

from sunhive_immich.application.client_gallery import ClientGallery
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable

_Handle = Annotated[str, Field(min_length=1, max_length=128)]
_Number = Annotated[int, Field(strict=True, ge=1, le=25)]


class HostAttachment(BaseModel):
    file_id: Annotated[str, Field(min_length=1, max_length=256, repr=False)]
    download_url: Annotated[str, Field(min_length=1, max_length=4096, repr=False)]
    mime_type: Annotated[str, Field(max_length=64)] | None = None
    file_name: Annotated[str, Field(max_length=256)] | None = Field(default=None, repr=False)


def _photo(jpeg: bytes) -> ImageContent:
    return ImageContent(type="image", data=b64encode(jpeg).decode("ascii"), mimeType="image/jpeg")


def register_client_edits(
    app: FastMCP,
    gallery: ClientGallery,
    attachment: Callable[[Actor, str, str], Awaitable[bytes]],
) -> None:
    """Register only for a bound client/actor with a configured, restricted attachment reader."""

    @app.tool(annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=True))
    async def edit_prepare(sheet: _Handle, number: _Number) -> list[TextContent | ImageContent]:
        """Ask a trusted reviewer before returning one sanitized preview for native client editing."""
        try:
            ticket, preview = await gallery.prepare(sheet, number)
        except TimeoutError:
            raise Unavailable from None
        return [TextContent(type="text", text=f"Edit ticket: {ticket}"), _photo(preview)]

    @app.tool(
        annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=True),
        meta={"openai/fileParams": ["file"]},
    )
    async def edit_receive(ticket: UUID, file: HostAttachment) -> dict[str, str]:
        """Stage the native edited file passed by the client. This does not publish it."""

        async def read() -> bytes:
            return await attachment(gallery.actor, file.file_id, file.download_url)

        return {"version": await gallery.receive(ticket, read)}

    @app.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def edit_compare(
        sheet: _Handle, number: _Number, version: _Handle
    ) -> list[TextContent | ImageContent]:
        """Compare the source preview against the staged AI edit before publication."""
        before, edited = await gallery.compare(sheet, number, version)
        return [
            TextContent(type="text", text="Original preview"),
            _photo(before),
            TextContent(type="text", text="AI edited draft"),
            _photo(edited),
        ]
