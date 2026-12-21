"""Operator transfer tools. All disclosures and external effects require terminal review."""

from dataclasses import asdict
from typing import Annotated, Literal
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sunhive_immich.adapters.mcp.schemas import Handle, StrictNumber
from sunhive_immich.adapters.mcp.staging import register_staging
from sunhive_immich.application.client_gallery import ClientGallery
from sunhive_immich.application.remote_transfers import RemoteTransfers
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import MAX_FOLDER_ITEMS

_WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)


def register_transfers(
    app: FastMCP,
    service: RemoteTransfers,
    *,
    uploads: bool,
    downloads: bool,
    galleries: bool,
    originals: bool = False,
    gallery: ClientGallery | None = None,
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

        if service.url_import is not None:

            @app.tool(annotations=_WRITE)
            async def transfer_import_url(
                url: Annotated[str, Field(min_length=1, max_length=1024)],
            ) -> dict[str, object]:
                """Review a public allowlisted HTTPS JPEG download, then review the sanitized upload separately."""
                return asdict(await service.import_url(url))

        if originals:
            if service.staging.originals:

                @app.tool(annotations=_WRITE)
                async def transfer_upload_original(
                    handles: Annotated[list[Handle], Field(min_length=1, max_length=4)],
                ) -> dict[str, object]:
                    """Review complete staged originals. Preserves private metadata, GPS and audio."""
                    return {
                        "results": [
                            asdict(item) for item in await service.uploads(handles, original=True)
                        ]
                    }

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
            sheet: Handle,
            number: StrictNumber,
            version: Handle,
            kind: Literal["recipe", "client"] = "recipe",
        ) -> dict[str, object]:
            """Publish a reviewed recipe or client draft as a new asset. Preserve the original."""
            if kind == "client":
                if gallery is None or service.lineage is None:
                    raise Unavailable
                return asdict(
                    await service.publish_client(
                        sheet, number, lambda: gallery.draft(sheet, number, version)
                    )
                )
            return asdict(await service.publish(sheet, number, version))

    if service.lineage is not None:

        @app.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
        async def version_source(derived: UUID) -> dict[str, object]:
            """Return the verified source and capture time of an authorized published version."""
            return asdict(await service.lookup_client_version(derived))

    if downloads:

        @app.tool(annotations=_WRITE)
        async def transfer_download_original(
            sheet: Handle, number: StrictNumber
        ) -> dict[str, object]:
            """Export an approved original including metadata to the private workspace. Return a receipt."""
            return asdict(await service.original(sheet, number))

        @app.tool(annotations=_WRITE)
        async def transfer_export_originals(
            sheet: Handle,
            numbers: Annotated[list[StrictNumber], Field(min_length=1, max_length=4)],
            template: Annotated[str, Field(max_length=48)] = "photo-{number}",
        ) -> dict[str, object]:
            """Save a reviewed ZIP of original images and playable video, including metadata and possible GPS. Use {number} and optional {sha256}."""
            return asdict(await service.original_gallery(sheet, numbers, template))

    if galleries:

        @app.tool(annotations=_WRITE)
        async def transfer_download_preview(
            sheet: Handle, number: StrictNumber
        ) -> dict[str, object]:
            """Save one reviewed sanitized JPEG or video poster in the private workspace."""
            return asdict(await service.preview_file(sheet, number))

        @app.tool(annotations=_WRITE)
        async def transfer_export_folder(
            asset_ids: Annotated[list[UUID], Field(min_length=1, max_length=MAX_FOLDER_ITEMS)],
            format: Literal["jpeg", "webp"] = "jpeg",
            edge: Annotated[int, Field(strict=True, ge=32, le=1024)] = 1024,
            quality: Annotated[int, Field(strict=True, ge=1, le=95)] = 84,
        ) -> dict[str, object]:
            """Export up to 200 reviewed browser-ready previews or posters with manifest, 64 MiB total. Receipt SHA-256 identifies the manifest."""
            return asdict(
                await service.folder(
                    tuple(asset_ids), webp=format == "webp", edge=edge, quality=quality
                )
            )

        @app.tool(annotations=_WRITE)
        async def transfer_export_gallery(
            sheet: Handle,
            numbers: Annotated[list[StrictNumber], Field(min_length=1, max_length=4)],
            format: Literal["jpeg", "webp"] = "jpeg",
            edge: Annotated[int, Field(strict=True, ge=32, le=1024)] = 1024,
            quality: Annotated[int, Field(strict=True, ge=1, le=95)] = 84,
            template: Annotated[str, Field(max_length=48)] = "photo-{number}",
        ) -> dict[str, object]:
            """Save an approved ZIP of sanitized previews, including video posters. Use {number} and optional {sha256}."""
            return asdict(
                await service.gallery(
                    sheet,
                    numbers,
                    webp=format == "webp",
                    edge=edge,
                    quality=quality,
                    template=template,
                )
            )

    if downloads or galleries:

        @app.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
        async def transfer_cleanup_scan(
            older_than_hours: Annotated[int, Field(strict=True, ge=0, le=8760)] = 24,
        ) -> dict[str, object]:
            """Dry run only. List verified session exports by age before individual cleanup."""
            return {
                "exports": [asdict(record) for record in service.exports.aged(older_than_hours)]
            }

        @app.tool(
            annotations=ToolAnnotations(
                readOnlyHint=False, destructiveHint=True, openWorldHint=False
            )
        )
        async def transfer_cleanup(file: Handle, dry_run: bool = True) -> dict[str, object]:
            """Inspect one session file or complete export folder. Deletion requires dry_run=false and terminal approval."""
            record = await service.cleanup(file, dry_run=dry_run)
            return {"deleted": not dry_run, **asdict(record)}
