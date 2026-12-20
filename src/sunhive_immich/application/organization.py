"""Prepare typed scene edits for the session approval engine."""

from uuid import UUID

from sunhive_immich.domain.operations import Change
from sunhive_immich.domain.organization import Edit, organize
from sunhive_immich.ports.organization import SceneStore


class Organization:
    def __init__(self, store: SceneStore) -> None:
        self._store = store

    def propose(
        self, action: Edit, ids: list[UUID], value: str = "", related: UUID | None = None
    ) -> Change:
        before = self._store.snapshot()
        updates = organize(before, action, tuple(ids), value, related)
        return self._store.stage(before, updates)
