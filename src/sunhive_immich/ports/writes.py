"""One request owns the comparison, dispatch and verification of an authorized intent."""

from typing import Protocol

from sunhive_immich.domain.writes import Intent


class Mutations(Protocol):
    @property
    def grants(self) -> dict[str, frozenset[str]]: ...
    async def inspect(self, intent: Intent) -> str: ...
    async def apply(self, intent: Intent) -> dict[str, object]: ...
