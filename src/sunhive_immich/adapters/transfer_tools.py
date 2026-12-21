"""Operator transfer tools. All disclosures and external effects require terminal review."""

from dataclasses import asdict
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sunhive_immich.adapters.mcp.schemas import Handle, StrictNumber
from sunhive_immich.adapters.mcp.staging import register_staging
from sunhive_immich.application.remote_transfers import RemoteTransfers

_WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)


def register_transfers(
    app: FastMCP,
    service: RemoteTransfers,
    *,
    uploads: bool,
    downloads: bool,
    galleries: bool,
    originals: bool = False,
) -> None:
    if uploads:
        register_staging(
            app, service.staging, ToolAnnotations(readOnlyHint=True, openWorldHint=False)
        )

        @app.tool(annotations=_WRITE)
        async def transfer_upload(
            handles: Annotated[list[Handle], Field(min_length=1, max_length=4)],
        ) -> dict[str, object]:
            """Consume staged JPEGs and request approval per sanitized preview. Never retry uncertain results."""
            return {"results": [asdict(item) for item in await service.uploads(handles)]}

        @app.tool(annotations=_WRITE)
        async def transfer_import(
            files: Annotated[list[Handle], Field(min_length=1, max_length=4)],
            source: Literal["inbox", "export"],
        ) -> dict[str, object]:
            """Review JPEG preview imports from the private inbox or current-session original receipts."""
            results = await service.uploads(files, origin=source)
            return {"results": [asdict(item) for item in results]}

        if originals:

            @app.tool(annotations=_WRITE)
            async def transfer_import_original(
                files: Annotated[list[Handle], Field(min_length=1, max_length=4)],
                source: Literal["inbox", "export"],
            ) -> dict[str, object]:
                """Upload approved original bytes including private metadata and possible GPS."""
                results = await service.uploads(files, origin=source, original=True)
                return {"results": [asdict(item) for item in results]}

        @app.tool(annotations=_WRITE)
        async def version_publish(
            sheet: Handle, number: StrictNumber, version: Handle
        ) -> dict[str, object]:
            """Publish an approved draft preview as a separate JPEG. Preserve the original."""
            return asdict(await service.publish(sheet, number, version))

    if downloads:

        @app.tool(annotations=_WRITE)
        async def transfer_download_original(
            sheet: Handle, number: StrictNumber
        ) -> dict[str, object]:
            """Export an approved original including metadata to the private workspace. Return a receipt."""
            return asdict(await service.original(sheet, number))

    if galleries:

        @app.tool(annotations=_WRITE)
        async def transfer_export_gallery(
            sheet: Handle, numbers: Annotated[list[StrictNumber], Field(min_length=1, max_length=4)]
        ) -> dict[str, object]:
            """Save an approved ZIP of deduplicated sanitized JPEG previews and a JSON manifest."""
            return asdict(await service.gallery(sheet, numbers))

    if downloads or galleries:

        @app.tool(
            annotations=ToolAnnotations(
                readOnlyHint=False, destructiveHint=True, openWorldHint=False
            )
        )
        async def transfer_cleanup(file: Handle, dry_run: bool = True) -> dict[str, object]:
            """Inspect one session export. Deletion requires dry_run=false and terminal approval."""
            record = await service.cleanup(file, dry_run=dry_run)
            return {"deleted": not dry_run, **asdict(record)}
