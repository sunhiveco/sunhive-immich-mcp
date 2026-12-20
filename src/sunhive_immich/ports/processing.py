from typing import Protocol

from sunhive_immich.domain.processing import EditRecipe


class PreviewWorker(Protocol):
    async def edit(self, jpeg: bytes, recipe: EditRecipe) -> bytes: ...
    async def probe(self) -> bool: ...
