"""Synthetic stdio projections. Only locally rendered thumbnails reach the sampler."""

import hashlib
import io
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from PIL import Image
from pydantic import Field

from sunhive_immich.adapters.mcp.schemas import Handle, StrictNumber
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.curation import (
    analyze,
    compare,
    details,
    plan_events,
    recommend,
    statistics,
)
from sunhive_immich.domain.curation import Sample
from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.photos import Unavailable

Group = Literal[
    "year", "month", "day", "hour", "city", "country", "folder", "camera", "lens", "kind"
]


def measure(jpeg: bytes) -> Sample:
    if not 0 < len(jpeg) <= PREVIEW_BYTES:
        raise Unavailable
    try:
        with Image.open(io.BytesIO(jpeg), formats=["JPEG"]) as image:
            if max(image.size) > 320 or image.mode != "RGB":
                raise Unavailable
            return Sample.measure(
                hashlib.sha256(jpeg).digest(),
                image.resize((8, 8), Image.Resampling.BOX).tobytes(),
                image.convert("L").resize((64, 64), Image.Resampling.BILINEAR).tobytes(),
            )
    except (ValueError, OSError, Image.DecompressionBombError):
        raise Unavailable from None


def register_curation(
    app: FastMCP,
    current: Callable[[], Browse],
    bounded: Callable[[], AbstractAsyncContextManager[None]],
    read: ToolAnnotations,
) -> None:
    @app.tool(annotations=read)
    async def asset_details(sheet: Handle, number: StrictNumber) -> dict[str, object]:
        """Show permitted metadata and labels for a numbered asset in this sheet."""
        async with bounded():
            return details(await current().selection(sheet), number)

    @app.tool(annotations=read)
    async def library_statistics(sheet: Handle, group_by: Group = "day") -> dict[str, object]:
        """Group the sheet's numbers and known bytes by a metadata field. Dates use capture offsets."""
        async with bounded():
            return statistics(await current().selection(sheet), group_by)

    @app.tool(annotations=read)
    async def curation_compare(sheet: Handle) -> dict[str, object]:
        """Measure thumbnail exposure and sharpness. Compare bursts and duplicate candidates. Originals unverified."""
        async with bounded():
            return compare(await analyze(current(), sheet, measure))

    @app.tool(annotations=read)
    async def curation_highlights(sheet: Handle, limit: StrictNumber = 6) -> dict[str, object]:
        """Suggest varied album picks using rendered thumbnails, ratings and favorites. No changes."""
        async with bounded():
            return recommend(await analyze(current(), sheet, measure), limit)

    @app.tool(annotations=read)
    async def curation_events(
        sheet: Handle, gap_hours: Annotated[int, Field(ge=1, le=168, strict=True)] = 6
    ) -> dict[str, object]:
        """Suggest chronological collections and labels. A gap greater than gap_hours starts a new event."""
        async with bounded():
            return plan_events(await current().selection(sheet), gap_hours)

    @app.tool(annotations=read)
    async def curation_book(
        sheet: Handle,
        limit: StrictNumber = 12,
        per_page: Annotated[int, Field(ge=1, le=6, strict=True)] = 2,
    ) -> dict[str, object]:
        """Plan a photo book with a suggested cover and chronological pages. No file or order is created."""
        async with bounded():
            return recommend(await analyze(current(), sheet, measure), limit, per_page=per_page)
