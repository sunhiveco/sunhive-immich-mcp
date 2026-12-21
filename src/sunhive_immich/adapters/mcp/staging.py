"""Shared session transfer staging and wire encoding."""

from base64 import b64decode, b64encode
from dataclasses import asdict
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sunhive_immich.adapters.mcp.schemas import Handle
from sunhive_immich.application.transfers import Chunk, Transfers
from sunhive_immich.domain.limits import BASE64_CHUNK_CHARS

LOCAL = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


def encoded(part: Chunk) -> dict[str, object]:
    return {
        "sha256": part.sha256,
        "size": part.size,
        "data": b64encode(part.data).decode(),
        "next_offset": part.next_offset,
    }


def register_staging(app: FastMCP, transfers: Transfers, read: ToolAnnotations) -> None:
    @app.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
    )
    async def transfer_cancel(handle: Handle, dry_run: bool = True) -> dict[str, object]:
        """Preview or discard one pending upload. Does not remove an Immich asset."""
        if dry_run:
            return {"discarded": False, **asdict(transfers.status(handle))}
        return {"discarded": True, "bytes": transfers.cancel(handle)}

    @app.tool(annotations=LOCAL)
    async def transfer_begin(size: int, sha256: Handle) -> dict[str, object]:
        """Begin or resume a bounded transfer by size and SHA-256."""
        key = transfers.begin(size, sha256)
        return {"handle": key, "reference": f"sunhive:{key}", **asdict(transfers.status(key))}

    @app.tool(annotations=LOCAL)
    async def transfer_chunk(
        handle: Handle, offset: int, data: Annotated[str, Field(max_length=BASE64_CHUNK_CHARS)]
    ) -> dict[str, object]:
        """Stage one base64 chunk. Repeating identical bytes is safe."""
        return asdict(transfers.append(handle, offset, b64decode(data, validate=True)))

    @app.tool(annotations=read)
    async def transfer_status(handle: Handle) -> dict[str, object]:
        """Report acknowledged bytes and any retained completion outcome."""
        return asdict(transfers.status(handle))
