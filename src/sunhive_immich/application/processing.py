"""Session-independent, bounded processing of already authorized preview bytes."""

import asyncio

from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.processing import EditRecipe
from sunhive_immich.ports.processing import PreviewWorker


class Processor:
    def __init__(self, worker: PreviewWorker) -> None:
        self._worker = worker
        self._slots = asyncio.BoundedSemaphore(2)

    async def preview(self, jpeg: bytes, recipe: EditRecipe) -> bytes:
        if (
            self._slots.locked()
            or type(recipe) is not EditRecipe
            or type(jpeg) is not bytes
            or not 0 < len(jpeg) <= 1_500_000
            or not jpeg.startswith(b"\xff\xd8")
        ):
            raise Unavailable
        try:
            async with self._slots, asyncio.timeout(8):
                return await self._worker.edit(jpeg, recipe)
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
