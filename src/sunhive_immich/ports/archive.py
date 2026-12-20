from typing import Protocol
from uuid import UUID

from sunhive_immich.domain.archive import History, Rendition


class Archive(Protocol):
    def history(self, source: UUID) -> History: ...
    def image(self, source: UUID, version: UUID) -> bytes: ...
    def apply(
        self, source: UUID, revision: int, primary: UUID | None, images: tuple[Rendition, ...]
    ) -> History: ...
