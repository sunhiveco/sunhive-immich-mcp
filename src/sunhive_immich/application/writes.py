"""Bind a named server action to its authorized target, current state and reviewer."""

from collections import OrderedDict
from collections.abc import Awaitable, Callable
from uuid import UUID

from sunhive_immich.application.operations import Operations
from sunhive_immich.domain.operations import Actor, Change, Outcome, Refused, State, Step
from sunhive_immich.domain.organization import Edit
from sunhive_immich.domain.writes import Intent, fingerprint
from sunhive_immich.ports.writes import Mutations

# Deliberately excludes member collections, deletion, sharing and jobs.
_BATCH_EDITS = frozenset(
    edit.value
    for edit in (
        Edit.FAVORITE,
        Edit.RATING,
        Edit.CAPTION,
        Edit.APPEND,
        Edit.ARCHIVE,
        Edit.UNARCHIVE,
        Edit.LOCATION,
        Edit.TAKEN,
        Edit.SHIFT,
    )
)


class Writer:
    def __init__(
        self,
        actor: Actor,
        handlers: tuple[Mutations, ...],
        enabled: frozenset[str],
        require: Callable[[frozenset[str]], Awaitable[None]],
    ):
        self._actor = actor
        self._require = require
        self._handlers: dict[str, Mutations] = {}
        self._staged: OrderedDict[int, tuple[Change, Intent]] = OrderedDict()
        self._receipt: dict[str, object] = {}
        self._blocked = False
        for handler in handlers:
            for name in handler.grants:
                if name in self._handlers:
                    raise Refused
                self._handlers[name] = handler
        self._batch = "metadata_batch" in enabled
        enabled = enabled - {"metadata_batch"}
        if self._batch and not enabled.intersection(_BATCH_EDITS):
            raise Refused
        if not enabled <= self._handlers.keys():
            raise Refused
        self._enabled = enabled

    def available(self, scopes: frozenset[str]) -> list[str]:
        return sorted(n for n in self._enabled if self._handlers[n].grants[n] <= scopes)

    def batch_actions(self, scopes: frozenset[str]) -> list[str]:
        if not self._batch:
            return []
        return sorted(_BATCH_EDITS.intersection(self.available(scopes)))

    def stage_batch(self, intents: tuple[Intent, ...]) -> tuple[Change, ...]:
        if (
            not self._batch
            or not 2 <= len(intents) <= 25
            or len({i.target for i in intents}) != len(intents)
            or any(
                i.action not in _BATCH_EDITS
                or i.action not in self._enabled
                or i.target is None
                or i.ids
                or i.related is not None
                for i in intents
            )
        ):
            raise Refused
        return tuple(self.stage(intent) for intent in intents)

    def stage(self, intent: Intent) -> Change:
        if self._blocked or intent.action not in self._enabled:
            raise Refused
        change = intent.change(self._actor.owner)
        self._staged[id(change)] = (change, intent)
        if len(self._staged) > 64:
            self._staged.popitem(last=False)
        return change

    def _resolve(self, actor: Actor, change: Change) -> tuple[Intent, Mutations]:
        record = self._staged.get(id(change))
        if self._blocked or actor != self._actor or not record or record[0] is not change:
            raise Refused
        intent = record[1]
        return intent, self._handlers[intent.action]

    async def inspect(self, actor: Actor, change: Change) -> State:
        intent, handler = self._resolve(actor, change)
        await self._require(handler.grants[intent.action])
        state = await handler.inspect(intent)
        return State(state, state)

    async def apply(self, actor: Actor, step: Step) -> State:
        intent, handler = self._resolve(actor, step.change)
        del self._staged[id(step.change)]
        self._blocked = True
        try:
            result = await handler.apply(intent)
            await self._require(handler.grants[intent.action])
        except Refused:
            self._blocked = False
            raise
        # Lost responses and failed verification leave this session blocked.
        self._receipt = result
        self._blocked = False
        return State("verified:" + fingerprint(result), step.before.content_digest)

    async def execute(self, operations: Operations, plan_id: UUID) -> dict[str, object]:
        # The stdio writer serializes complete calls, including review and delivery.
        try:
            result = await operations.execute(plan_id)
            if result.total > 1:
                # Only the verified prefix is certain. Never return a prior item's
                # receipt as if it represented the whole batch.
                states = ["verified"] * result.completed
                if result.completed < result.total:
                    states.append(result.outcome.value)
                    states.extend(["not_attempted"] * (result.total - len(states)))
                return {
                    "plan_id": str(plan_id),
                    "outcome": result.outcome.value,
                    "partial": result.partial,
                    "completed": result.completed,
                    "total": result.total,
                    "items": [
                        {"number": number, "outcome": status}
                        for number, status in enumerate(states, 1)
                    ],
                }
            return {
                "plan_id": str(plan_id),
                "outcome": result.outcome.value,
                "result": self._receipt if result.outcome == Outcome.COMPLETE else {},
            }
        finally:
            self._receipt = {}
