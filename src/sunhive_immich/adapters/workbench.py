"""Generated stdio tools only. Never register this module on a pilot."""

import json
from base64 import b64decode, b64encode
from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ImageContent, ToolAnnotations
from pydantic import Field

from sunhive_immich.application.archive import ArchiveChange
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.transfers import Transfers, gallery
from sunhive_immich.application.versions import Versions
from sunhive_immich.domain.archive import History, digest
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.ports.archive import Archive
from sunhive_immich.ports.operations import Reviewer

Number = Annotated[int, Field(ge=1, le=25)]
Handle = Annotated[str, Field(min_length=1, max_length=64)]
LOCAL = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


def chunk(data: bytes, offset: int) -> dict[str, object]:
    if not 0 <= offset < len(data):
        raise Unavailable
    part = data[offset : offset + 196608]
    end = offset + len(part)
    return {
        "sha256": digest(data),
        "size": len(data),
        "data": b64encode(part).decode(),
        "next_offset": end if end < len(data) else None,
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


def register_workbench(
    app: FastMCP,
    current: Callable[[], Browse],
    bounded: Callable[..., Any],
    read: ToolAnnotations,
    drafts: Callable[[], Versions],
    store: Archive,
    reviewer: Reviewer,
    actor: Actor,
    transfers: Transfers,
) -> None:
    async def source(sheet: str, number: int) -> UUID:
        rows = await current().selection(sheet)
        if not 1 <= number <= len(rows):
            raise Unavailable
        return rows[number - 1].id

    async def save(
        sheet: str, number: int, version: str | None, primary: UUID | None
    ) -> dict[str, object]:
        async with bounded():
            root = await source(sheet, number)
            images = (
                await drafts().export_branch(current(), sheet, number, version) if version else ()
            )

        async def recheck() -> str:
            async with bounded():
                if await source(sheet, number) != root:
                    raise Unavailable
                return digest(await current().image(sheet, number))

        change = ArchiveChange(store, actor, root, recheck, images, primary)
        return describe(await change.commit(reviewer))

    @app.tool(annotations=LOCAL)
    async def version_save(sheet: Handle, number: Number, version: Handle) -> dict[str, object]:
        """Request terminal approval to save this generated draft and its ancestors locally."""
        return await save(sheet, number, version, None)

    @app.tool(annotations=read)
    async def version_history(sheet: Handle, number: Number) -> dict[str, object]:
        """List saved local versions and their source. IDs differ from temporary draft handles."""
        async with bounded():
            return describe(store.history(await source(sheet, number)))

    @app.tool(annotations=LOCAL)
    async def version_set_primary(
        sheet: Handle, number: Number, primary: UUID
    ) -> dict[str, object]:
        """Select a saved version in the local archive. Supply the source ID to revert."""
        return await save(sheet, number, None, primary)

    async def resolve(sheet: str, number: int, version: UUID | None) -> bytes:
        root = await source(sheet, number)
        original = await current().image(sheet, number)
        if version is None or version == root:
            return original
        if not any(
            e.id == version and e.original == digest(original) for e in store.history(root).entries
        ):
            raise Unavailable
        return store.image(root, version)

    @app.tool(annotations=read)
    async def version_view(
        sheet: Handle, number: Number, version: UUID | None = None
    ) -> list[ImageContent]:
        """View the original and a saved version. Omitting version selects the local primary."""
        async with bounded():
            primary = version or store.history(await source(sheet, number)).primary
            return [
                Image(data=await resolve(sheet, number, v), format="jpeg").to_image_content()
                for v in (None, primary)
            ]

    @app.tool(annotations=read)
    async def transfer_download(
        sheet: Handle,
        number: Number,
        version: UUID | None = None,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, object]:
        """Read one generated JPEG chunk. Use next_offset until null, then check SHA-256."""
        async with bounded():
            image = await resolve(sheet, number, version)
            return chunk(image, offset)

    @app.tool(annotations=read)
    async def transfer_gallery(
        sheet: Handle,
        numbers: Annotated[list[Number], Field(min_length=1, max_length=4)],
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, object]:
        """Export a reproducible ZIP of generated previews and a deduplicated manifest. Follow next_offset."""
        async with bounded():
            if len(set(numbers)) != len(numbers):
                raise Unavailable
            images = [(n, await current().image(sheet, n)) for n in numbers]
            await current().selection(sheet)
            return chunk(gallery(images), offset)

    @app.tool(annotations=read)
    async def processing_health() -> dict[str, object]:
        """Check this local worker with a generated image. No server queue access."""
        async with bounded():
            return {"scope": "local worker", "ready": await drafts().processor.health()}

    @app.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
    )
    async def transfer_cancel(handle: Handle, dry_run: bool = True) -> dict[str, object]:
        """Preview or discard one in-memory staging buffer. No filesystem access."""
        if dry_run:
            return {"discarded": False, **transfers.status(handle)}
        return {"discarded": True, "bytes": transfers.cancel(handle)}

    @app.tool(annotations=LOCAL)
    async def transfer_begin(size: int, sha256: Handle) -> dict[str, object]:
        """Begin or resume an in-memory verification transfer for a generated JPEG."""
        key = transfers.begin(size, sha256)
        return {"handle": key, **transfers.status(key)}

    @app.tool(annotations=LOCAL)
    async def transfer_chunk(
        handle: Handle, offset: int, data: Annotated[str, Field(max_length=262144)]
    ) -> dict[str, object]:
        """Stage one base64 chunk in memory. Repeating identical bytes is safe."""
        return transfers.append(handle, offset, b64decode(data, validate=True))

    @app.tool(annotations=read)
    async def transfer_status(handle: Handle) -> dict[str, object]:
        """Report acknowledged bytes. Handles expire in five minutes."""
        return transfers.status(handle)

    @app.tool(annotations=LOCAL)
    async def transfer_finish(
        handle: Handle, sheet: Handle, number: Number, version: UUID | None = None
    ) -> dict[str, object]:
        """Verify against a generated rendition and discard staging. Never import an external file."""
        async with bounded():
            known = await resolve(sheet, number, version)
            if transfers.finish(handle) != known:
                raise Unavailable
            return {"duplicate": True, "sha256": digest(known), "uploaded": False}
