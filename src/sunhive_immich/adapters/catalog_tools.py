"""Opt-in stdio account directory. Ownership and key checks belong to the reader."""

from dataclasses import asdict
from typing import Annotated, Literal
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from sunhive_immich.domain.collections import CatalogItem, CatalogPage
from sunhive_immich.ports.catalog import Catalog

Name = Annotated[str, Field(max_length=128)]
Page = Annotated[int, Field(strict=True, ge=1, le=1000)]


def _item(row: CatalogItem) -> dict[str, object]:
    return {
        k: str(v)
        if isinstance(v, UUID)
        else list(map(str, v))
        if k == "members" and v is not None
        else v
        for k, v in asdict(row).items()
        if v is not None or k == "name"
    }


def _list(page: CatalogPage) -> dict[str, object]:
    return {"items": [_item(row) for row in page.items], "more": page.more}


def register_catalog(app: FastMCP, reader: Catalog) -> None:
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)

    if reader.supports("albums"):

        @app.tool(annotations=read)
        async def album_list(
            name: Name = "", page: Page = 1, sort: Literal["name", "newest", "size"] = "name"
        ) -> dict[str, object]:
            """List private albums owned by this account. Up to 25 matches per page."""
            return _list(await reader.catalog("albums", name=name, page=page, sort=sort))

        @app.tool(annotations=read)
        async def album_details(
            id: UUID,
            include_assets: Annotated[int, Field(strict=True, ge=0, le=100)] = 0,
            page: Page = 1,
        ) -> dict[str, object]:
            """Inspect a private album by exact ID, including description and member count."""
            return _item(
                (
                    await reader.catalog("albums", uid=id, include_assets=include_assets, page=page)
                ).items[0]
            )

    if reader.supports("people"):

        @app.tool(annotations=read)
        async def person_find(
            name: Name = "",
            page: Page = 1,
            sort: Literal["name", "count"] = "name",
            with_count: bool = False,
            include_hidden: bool = False,
        ) -> dict[str, object]:
            """Find visible unshared people. Confirm ambiguous IDs. Empty names include unnamed people."""
            return _list(
                await reader.catalog(
                    "people",
                    name=name,
                    page=page,
                    sort=sort,
                    with_count=with_count,
                    include_hidden=include_hidden,
                )
            )

        @app.tool(annotations=read)
        async def person_details(id: UUID, with_count: bool = False) -> dict[str, object]:
            """Read a visible unshared person's name and favorite flag without facial imagery."""
            return _item((await reader.catalog("people", uid=id, with_count=with_count)).items[0])

    if reader.supports("tags"):

        @app.tool(annotations=read)
        async def tag_list(name: Name = "", page: Page = 1) -> dict[str, object]:
            """List account tags by name or hierarchy substring, 25 results per page."""
            return _list(await reader.catalog("tags", name=name, page=page))

        @app.tool(annotations=read)
        async def tag_details(id: UUID) -> dict[str, object]:
            """Inspect a tag by ID, including its parent and full name."""
            return _item((await reader.catalog("tags", uid=id)).items[0])

    if reader.supports("queues"):

        @app.tool(annotations=read)
        async def processing_status() -> dict[str, object]:
            """Read server-wide queue counters as an authorized administrator. No job contents."""
            return {"scope": "server", "queues": [asdict(q) for q in await reader.queues()]}

    if reader.supports("events"):

        @app.tool(annotations=read)
        async def event_discover(
            value: Annotated[str, Field(min_length=1, max_length=2048)],
        ) -> dict[str, object]:
            """Dry-run event settings JSON. Review candidate albums and exact IDs before filing."""
            report = await reader.discover(value)
            return {
                "album": report.title,
                "asset_ids": list(map(str, report.ids)),
                "existing_candidates": [
                    {"id": str(uid), "name": name} for uid, name in report.candidates
                ],
                "by_camera": dict(report.cameras),
                "value": report.settings,
                "writes": False,
            }
