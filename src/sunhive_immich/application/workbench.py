"""Coordinate generated-media reads and reviewed saves within one stdio session.

Only the callbacks provided by the composition root select the current session.
Release bounded rendering capacity while the human reviews a change.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from uuid import UUID

from sunhive_immich.application.archive import ArchiveChange
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.transfers import Chunk, Transfers, chunk, gallery
from sunhive_immich.application.versions import Versions
from sunhive_immich.domain.archive import History, digest
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.ports.archive import Archive
from sunhive_immich.ports.operations import Reviewer


@dataclass(frozen=True, slots=True)
class Workbench:
    current: Callable[[], Browse]
    drafts: Callable[[], Versions]
    store: Archive
    reviewer: Reviewer
    actor: Actor
    transfers: Transfers
    bounded: Callable[[], AbstractAsyncContextManager[None]]

    async def history(self, sheet: str, number: int) -> History:
        async with self.bounded():
            return self.store.history(await self.current().source_id(sheet, number))

    async def save(
        self, sheet: str, number: int, *, version: str | None = None, primary: UUID | None = None
    ) -> History:
        if (version is None) == (primary is None):
            raise Unavailable
        async with self.bounded():
            browse = self.current()
            root = await browse.source_id(sheet, number)
            drafts = self.drafts()
            images = (
                await drafts.export_branch(browse, sheet, number, version)
                if version is not None
                else ()
            )

        async def recheck() -> str:
            async with self.bounded():
                if self.current() is not browse or self.drafts() is not drafts:
                    raise Unavailable
                if await browse.source_id(sheet, number) != root:
                    raise Unavailable
                original = await browse.image(sheet, number)
                if version is not None:
                    drafts.require_branch(sheet, number, version)
                return digest(original)

        change = ArchiveChange(self.store, self.actor, root, recheck, images, primary)
        return await change.commit(self.reviewer)

    async def _pair(
        self, sheet: str, number: int, version: UUID | None, *, use_primary: bool = False
    ) -> tuple[bytes, bytes]:
        browse = self.current()
        root = await browse.source_id(sheet, number)
        original = await browse.image(sheet, number)
        if version is None and not use_primary:
            return original, original
        history = self.store.history(root)
        selected = version if version is not None else history.primary
        if selected == root:
            return original, original
        entry = next((e for e in history.entries if e.id == selected), None)
        if entry is None or entry.original != digest(original):
            raise Unavailable
        return original, self.store.image(root, selected)

    async def view(self, sheet: str, number: int, version: UUID | None) -> tuple[bytes, bytes]:
        async with self.bounded():
            return await self._pair(sheet, number, version, use_primary=True)

    async def download(self, sheet: str, number: int, version: UUID | None, offset: int) -> Chunk:
        async with self.bounded():
            _, image = await self._pair(sheet, number, version)
            return chunk(image, offset)

    async def download_gallery(self, sheet: str, numbers: list[int], offset: int) -> Chunk:
        async with self.bounded():
            requested = list(numbers)
            frames = await self.current().images(sheet, requested)
            return chunk(gallery(list(zip(requested, frames, strict=True))), offset)

    async def finish(self, handle: str, sheet: str, number: int, version: UUID | None) -> str:
        async with self.bounded():
            _, known = await self._pair(sheet, number, version)
            if self.transfers.finish(handle) != known:
                raise Unavailable
            return digest(known)

    async def health(self) -> bool:
        async with self.bounded():
            return await self.drafts().processor.health()
