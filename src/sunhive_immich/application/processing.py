"""Session-independent, bounded processing of already authorized preview bytes."""

import asyncio

from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.processing import COMPOSITIONS, Composition, EditRecipe
from sunhive_immich.ports.processing import PreviewWorker


def _valid(jpeg: bytes) -> bool:
    return type(jpeg) is bytes and 0 < len(jpeg) <= PREVIEW_BYTES and jpeg.startswith(b"\xff\xd8")


class Processor:
    def __init__(self, worker: PreviewWorker) -> None:
        self._worker = worker
        self._slots = asyncio.BoundedSemaphore(2)

    async def preview(self, jpeg: bytes, recipe: EditRecipe) -> bytes:
        if self._slots.locked() or type(recipe) is not EditRecipe or not _valid(jpeg):
            raise Unavailable
        try:
            async with self._slots, asyncio.timeout(8):
                return await self._worker.edit(jpeg, recipe)
        except TimeoutError:
            raise Unavailable from None

    async def export(self, jpeg: bytes, *, webp: bool, edge: int, quality: int) -> bytes:
        if (
            self._slots.locked()
            or not _valid(jpeg)
            or type(webp) is not bool
            or type(edge) is not int
            or type(quality) is not int
            or not 1 <= edge <= 1024
            or not 1 <= quality <= 95
        ):
            raise Unavailable
        try:
            async with self._slots, asyncio.timeout(8):
                return await self._worker.export(jpeg, webp=webp, edge=edge, quality=quality)
        except TimeoutError:
            raise Unavailable from None

    async def batch(self, jpegs: list[bytes], recipe: EditRecipe) -> list[bytes]:
        if not 1 <= len(jpegs) <= 4 or not all(map(_valid, jpegs)):
            raise Unavailable
        sources = tuple(jpegs)
        try:
            async with asyncio.timeout(16):
                return [await self.preview(source, recipe) for source in sources]
        except TimeoutError:
            raise Unavailable from None

    async def compose(self, jpegs: list[bytes], mode: Composition) -> bytes:
        if (
            self._slots.locked()
            or type(mode) is not str
            or mode not in COMPOSITIONS
            or not 2 <= len(jpegs) <= 4
            or not all(map(_valid, jpegs))
        ):
            raise Unavailable
        try:
            async with self._slots, asyncio.timeout(8):
                return await self._worker.compose(list(jpegs), mode)
        except TimeoutError:
            raise Unavailable from None

    async def health(self) -> bool:
        if self._slots.locked():
            return False
        try:
            async with self._slots, asyncio.timeout(8):
                return await self._worker.probe()
        except (TimeoutError, Unavailable):
            return False
