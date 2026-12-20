"""Typed scene access and conditional staging. No raw patch input."""

from typing import Protocol

from sunhive_immich.domain.operations import Change
from sunhive_immich.domain.organization import Scene


class SceneStore(Protocol):
    def snapshot(self) -> tuple[Scene, ...]: ...
    def stage(self, before: tuple[Scene, ...], updates: tuple[Scene, ...]) -> Change: ...
