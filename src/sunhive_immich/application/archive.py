"""Review one immutable local archive change through the shared operation engine."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from time import monotonic
from uuid import UUID

from sunhive_immich.application.operations import Operations
from sunhive_immich.domain.archive import History, Rendition, digest
from sunhive_immich.domain.operations import Action, Actor, Change, Outcome, Refused, State, Step
from sunhive_immich.ports.archive import Archive
from sunhive_immich.ports.operations import Reviewer


@dataclass(frozen=True, slots=True)
class ArchiveChange:
    store: Archive
    actor: Actor
    source: UUID
    recheck: Callable[[], Awaitable[str]]
    images: tuple[Rendition, ...] = ()
    primary: UUID | None = None

    _bound: Change = field(init=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_bound", self._proposal(self.store.history(self.source)))

    def _proposal(self, history: History) -> Change:
        history.validate_change(history.revision, self.primary, self.images)
        primary_checksum = None
        if self.primary is not None and self.primary != self.source:
            primary_checksum = digest(self.store.image(self.source, self.primary))
        args = json.dumps(
            {
                "destination": "local demo archive",
                "primary": str(self.primary) if self.primary else None,
                "primary_sha256": primary_checksum,
                "steps": [
                    {
                        "recipe": json.loads(r.recipes[-1]),
                        "sha256": r.checksum,
                        "source_sha256": r.original,
                    }
                    for r in self.images
                ],
            },
            sort_keys=True,
        ).encode()
        return Change(Action.SAVE_VERSION, self.source, args)

    async def inspect(self, actor: Actor, change: Change) -> State:
        if actor != self.actor or change != self._bound:
            raise Refused
        original = await self.recheck()
        history = self.store.history(self.source)
        if (
            change != self._proposal(history)
            or any(i.original != original for i in self.images)
            or any(e.original != original for e in history.entries)
        ):
            raise Refused
        return State(str(history.revision), original)

    async def apply(self, actor: Actor, step: Step) -> State:
        # Operations has just re-inspected the exact proposal and checked expiry.
        # Never yield between that check and the repository's atomic revision check.
        if actor != self.actor or step.change != self._bound:
            raise Refused
        after = self.store.apply(self.source, int(step.before.revision), self.primary, self.images)
        return State(str(after.revision), step.before.content_digest)

    async def commit(
        self, reviewer: Reviewer, *, clock: Callable[[], float] = monotonic
    ) -> History:
        ops = Operations(self.actor, self, reviewer, clock=clock)
        plan = await ops.preview((self._bound,))
        result = await ops.execute(plan.id)
        if result.outcome != Outcome.COMPLETE:
            raise Refused
        return self.store.history(self.source)
