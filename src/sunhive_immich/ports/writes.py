"""One request owns the comparison, dispatch and verification of an authorized intent."""

from typing import Protocol, runtime_checkable

from sunhive_immich.domain.writes import Intent


class Mutations(Protocol):
    @property
    def grants(self) -> dict[str, frozenset[str]]: ...
    async def inspect(self, intent: Intent) -> str: ...
    async def apply(self, intent: Intent) -> dict[str, object]: ...


@runtime_checkable
class ReversibleMutations(Mutations, Protocol):
    """The provider can derive a bounded inverse from its most recent inspection."""

    def inverse(self, intent: Intent) -> Intent | None: ...
    def asset_revision(self) -> str | None: ...
