from typing import Protocol

from sunhive_immich.domain.operations import Actor, Change, Plan, State, Step


class Reviewer(Protocol):
    async def confirm(self, plan: Plan) -> bool:
        """Display the complete plan in a trusted surface and obtain a fresh human response."""
        ...


class OperationBackend(Protocol):
    async def inspect(self, actor: Actor, change: Change) -> State:
        """Authorize this exact operation and return a fresh snapshot. Raise Refused on denial."""
        ...

    async def apply(self, actor: Actor, step: Step) -> State:
        """Conditionally apply once, verify the effect and return the observed post-state.

        Raise Refused only on certain non-execution. Other failures are ambiguous.
        """
        ...
