"""Generated stdio tools only. Never register this module on a pilot."""

import json
from base64 import b64decode, b64encode
from dataclasses import asdict
from typing import Annotated
from uuid import UUID

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ImageContent, ToolAnnotations
from pydantic import Field

from sunhive_immich.adapters.mcp.schemas import Handle, Number
from sunhive_immich.application.transfers import Chunk
from sunhive_immich.application.workbench import Workbench
from sunhive_immich.domain.archive import History
from sunhive_immich.domain.limits import BASE64_CHUNK_CHARS

LOCAL = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


def encoded(part: Chunk) -> dict[str, object]:
    return {
        "sha256": part.sha256,
        "size": part.size,
        "data": b64encode(part.data).decode(),
        "next_offset": part.next_offset,
    }


def describe(history: History) -> dict[str, object]:
    return {
        "source": str(history.source),
        "primary": str(history.primary),
        "revision": history.revision,
        "versions": [
            {
                "id": str(e.id),
                "parent": str(e.parent),
                "sha256": e.checksum,
                "original_sha256": e.original,
                "recipe": json.loads(e.recipes[-1]),
                "created_utc": e.created,
            }
            for e in history.entries
        ],
    }


def register_workbench(app: FastMCP, read: ToolAnnotations, workbench: Workbench) -> None:
    transfers = workbench.transfers

    @app.tool(annotations=LOCAL)
    async def version_save(sheet: Handle, number: Number, version: Handle) -> dict[str, object]:
        """Request terminal approval to save this generated draft and its ancestors locally."""
        return describe(await workbench.save(sheet, number, version=version))

    @app.tool(annotations=read)
    async def version_history(sheet: Handle, number: Number) -> dict[str, object]:
        """List saved local versions and their source. IDs differ from temporary draft handles."""
        return describe(await workbench.history(sheet, number))

    @app.tool(annotations=LOCAL)
    async def version_set_primary(
        sheet: Handle, number: Number, primary: UUID
    ) -> dict[str, object]:
        """Select a saved version in the local archive. Supply the source ID to revert."""
        return describe(await workbench.save(sheet, number, primary=primary))

    @app.tool(annotations=read)
    async def version_view(
        sheet: Handle, number: Number, version: UUID | None = None
    ) -> list[ImageContent]:
        """View the original and a saved version. Omitting version selects the local primary."""
        pair = await workbench.view(sheet, number, version)
        return [Image(data=image, format="jpeg").to_image_content() for image in pair]

    @app.tool(annotations=read)
    async def transfer_download(
        sheet: Handle,
        number: Number,
        version: UUID | None = None,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, object]:
        """Read one generated JPEG chunk. Use next_offset until null, then check SHA-256."""
        return encoded(await workbench.download(sheet, number, version, offset))

    @app.tool(annotations=read)
    async def transfer_gallery(
        sheet: Handle,
        numbers: Annotated[list[Number], Field(min_length=1, max_length=4)],
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, object]:
        """Export a reproducible ZIP of generated previews and a deduplicated manifest. Follow next_offset."""
        return encoded(await workbench.download_gallery(sheet, numbers, offset))

    @app.tool(annotations=read)
    async def processing_health() -> dict[str, object]:
        """Check this local worker with a generated image. No server queue access."""
        return {"scope": "local worker", "ready": await workbench.health()}

    @app.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
    )
    async def transfer_cancel(handle: Handle, dry_run: bool = True) -> dict[str, object]:
        """Preview or discard one in-memory staging buffer. No filesystem access."""
        if dry_run:
            return {"discarded": False, **asdict(transfers.status(handle))}
        return {"discarded": True, "bytes": transfers.cancel(handle)}

    @app.tool(annotations=LOCAL)
    async def transfer_begin(size: int, sha256: Handle) -> dict[str, object]:
        """Begin or resume an in-memory verification transfer for a generated JPEG."""
        key = transfers.begin(size, sha256)
        return {"handle": key, **asdict(transfers.status(key))}

    @app.tool(annotations=LOCAL)
    async def transfer_chunk(
        handle: Handle, offset: int, data: Annotated[str, Field(max_length=BASE64_CHUNK_CHARS)]
    ) -> dict[str, object]:
        """Stage one base64 chunk in memory. Repeating identical bytes is safe."""
        return asdict(transfers.append(handle, offset, b64decode(data, validate=True)))

    @app.tool(annotations=read)
    async def transfer_status(handle: Handle) -> dict[str, object]:
        """Report acknowledged bytes. Handles expire in five minutes."""
        return asdict(transfers.status(handle))

    @app.tool(annotations=LOCAL)
    async def transfer_finish(
        handle: Handle, sheet: Handle, number: Number, version: UUID | None = None
    ) -> dict[str, object]:
        """Verify against a generated rendition and discard staging. Never import an external file."""
        checksum = await workbench.finish(handle, sheet, number, version)
        return {"duplicate": True, "sha256": checksum, "uploaded": False}
