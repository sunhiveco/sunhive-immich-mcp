"""Approval orchestration. No public approval token or client-supplied confirmation."""

import asyncio
from collections import OrderedDict, deque
from collections.abc import Callable
from time import monotonic
from uuid import UUID, uuid4

from sunhive_immich.domain.operations import (
    APPROVAL_SECONDS,
    MAX_METADATA_BATCH,
    Action,
    Actor,
    Change,
    Outcome,
    Plan,
    Refused,
    Result,
    State,
    Step,
)
from sunhive_immich.ports.operations import OperationBackend, Reviewer


class Operations:
    """One instance per authenticated MCP session and event loop."""

    def __init__(
        self,
        actor: Actor,
        backend: OperationBackend,
        reviewer: Reviewer,
        *,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if not actor.owner.int or not actor.session.int:
            raise Refused
        self._actor = actor
        self._backend = backend
        self._reviewer = reviewer
        self._clock = clock
        self._pending: OrderedDict[UUID, Plan] = OrderedDict()
        self._undo: OrderedDict[UUID, tuple[float, tuple[Step, ...]]] = OrderedDict()
        self._history: deque[Result] = deque(maxlen=100)
        self._generation = 0
        self._lock = asyncio.Lock()

    def invalidate(self) -> None:
        """Cancel pending and in-review plans on disconnect, revocation or identity change."""
        self._generation += 1
        self._pending.clear()
        self._undo.clear()

    @property
    def history(self) -> tuple[Result, ...]:
        return tuple(self._history)

    def _check(self, generation: int, expires: float) -> None:
        if generation != self._generation:
            raise Refused
        if self._clock() >= expires:
            raise _Expired

    async def _inspect(self, change: Change) -> State:
        try:
            state = await self._backend.inspect(self._actor, change)
            inverse = state.inverse
            if inverse is not None and (
                inverse.target != change.target
                or inverse.action != change.action
                or change.action
                not in {Action.RENAME_ALBUM, Action.FAVORITE, Action.ORGANIZE, Action.REMOTE}
            ):
                raise Refused
            return state
        except Exception:
            self.invalidate()
            raise Refused from None

    async def preview(self, changes: tuple[Change, ...]) -> Plan:
        if (
            type(changes) is not tuple
            or not 1 <= len(changes) <= MAX_METADATA_BATCH
            or (
                len(changes) > 25
                and any(not isinstance(c, Change) or c.action != Action.REMOTE for c in changes)
            )
        ):
            raise Refused
        if any(type(c) is not Change for c in changes) or len({c.target for c in changes}) != len(
            changes
        ):
            raise Refused
        generation = self._generation
        steps = tuple([Step(c, await self._inspect(c)) for c in changes])
        return self._remember(steps, generation)

    def _remember(
        self, steps: tuple[Step, ...], generation: int, undo_of: UUID | None = None
    ) -> Plan:
        if generation != self._generation:
            raise Refused
        plan = Plan(uuid4(), self._actor, steps, self._clock() + APPROVAL_SECONDS, undo_of)
        self._pending[plan.id] = plan
        if len(self._pending) > 32:
            self._pending.popitem(last=False)
        return plan

    async def preview_undo(self, source: UUID) -> Plan:
        """Only a fully verified and wholly reversible batch is eligible."""
        record = self._undo.pop(source, None)
        if record is None:
            raise Refused
        generation = self._generation
        expires, steps = record
        self._check(generation, expires)
        for step in steps:
            if await self._inspect(step.change) != step.before:
                raise Refused
        self._check(generation, expires)
        return self._remember(steps, generation, source)

    async def execute(self, plan_id: UUID) -> Result:
        # Claim before any await. A rejected, interrupted or expired plan is spent.
        plan = self._pending.pop(plan_id, None)
        if plan is None:
            raise Refused
        generation = self._generation
        completed = 0
        rollback: list[Step] = []
        outcome = Outcome.DENIED
        try:
            self._check(generation, plan.expires)
            if await self._reviewer.confirm(plan) is not True:
                raise Refused
            async with self._lock:
                for step in plan.steps:
                    self._check(generation, plan.expires)
                    current = await self._inspect(step.change)
                    self._check(generation, plan.expires)
                    if current != step.before:
                        outcome = Outcome.STALE
                        break
                    outcome = Outcome.UNCERTAIN
                    try:
                        after = await self._backend.apply(self._actor, step)
                    except Refused:
                        outcome = Outcome.FAILED
                        break
                    if not isinstance(after, State) or after.revision == current.revision:
                        break
                    completed += 1
                    outcome = Outcome.DENIED
                    # Keep the approved instance. The fresh check established value equality.
                    if step.before.inverse is not None:
                        rollback.append(Step(step.before.inverse, after))
                    if generation != self._generation:
                        break
                else:
                    outcome = Outcome.COMPLETE
                    if len(rollback) == completed and plan.undo_of is None:
                        self._undo[plan.id] = (self._clock() + 300, tuple(reversed(rollback)))
                        if len(self._undo) > 32:
                            self._undo.popitem(last=False)
        except _Expired:
            outcome = Outcome.EXPIRED
        except Refused:
            outcome = Outcome.DENIED
        except Exception:
            # A dispatch failure may hide a committed change. Only failures
            # before dispatch can safely be classified as a refusal.
            if outcome != Outcome.UNCERTAIN:
                outcome = Outcome.DENIED
        finally:
            if outcome == Outcome.UNCERTAIN:
                self.invalidate()
            result = Result(plan.id, outcome, completed, len(plan.steps), plan.undo_of)
            self._history.append(result)
        return result


class _Expired(Refused):
    pass
