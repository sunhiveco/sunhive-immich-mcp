"""Commit only a reviewed branch or primary selection in the local demo."""

import json
from collections.abc import Awaitable, Callable
from uuid import UUID

from sunhive_immich.application.operations import Operations
from sunhive_immich.domain.archive import History, Rendition
from sunhive_immich.domain.operations import Action, Actor, Change, Outcome, Refused, State, Step
from sunhive_immich.ports.archive import Archive
from sunhive_immich.ports.operations import Reviewer


class ArchiveChange:
    def __init__(
        self,
        store: Archive,
        actor: Actor,
        source: UUID,
        recheck: Callable[[], Awaitable[str]],
        images: tuple[Rendition, ...] = (),
        primary: UUID | None = None,
    ):
        self.store = store
        self.actor = actor
        self.source = source
        self.recheck = recheck
        self.images = images
        self.primary = primary

    async def inspect(self, actor: Actor, change: Change) -> State:
        if (
            actor != self.actor
            or change.target != self.source
            or change.action != Action.SAVE_VERSION
        ):
            raise Refused
        original = await self.recheck()
        history = self.store.history(self.source)
        if any(i.original != original for i in self.images) or any(
            e.original != original for e in history.entries
        ):
            raise Refused
        if (
            self.primary is not None
            and self.primary != self.source
            and not any(e.id == self.primary for e in history.entries)
        ):
            raise Refused
        return State(str(history.revision), original)

    async def apply(self, actor: Actor, step: Step) -> State:
        if await self.inspect(actor, step.change) != step.before:
            raise Refused
        after = self.store.apply(self.source, int(step.before.revision), self.primary, self.images)
        return State(str(after.revision), step.before.content_digest)

    async def commit(self, reviewer: Reviewer) -> History:
        args = json.dumps(
            {
                "destination": "local demo archive",
                "primary": str(self.primary) if self.primary else None,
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
        ops = Operations(self.actor, self, reviewer)
        plan = await ops.preview((Change(Action.SAVE_VERSION, self.source, args),))
        result = await ops.execute(plan.id)
        if result.outcome != Outcome.COMPLETE:
            raise Refused
        return self.store.history(self.source)
