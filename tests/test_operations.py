import asyncio
from dataclasses import replace
from uuid import UUID

import pytest

from sunhive_immich.application.operations import Operations
from sunhive_immich.domain.operations import Action, Actor, Change, Outcome, Refused, State

ACTOR = Actor(UUID(int=1), UUID(int=2))
ONE = Change(Action.RENAME_ALBUM, UUID(int=10), b"private name")
TWO = replace(ONE, target=UUID(int=11))


class Fixture:
    def __init__(self):
        self.now = 0
        self.allow = True
        self.authorized = True
        self.pause = None
        self.reviews = []
        self.changes = []
        self.failure = None
        self.state = {
            c.target: State("0", "source digest", replace(c, arguments=b"old name"))
            for c in (ONE, TWO)
        }

    def engine(self):
        return Operations(ACTOR, self, self, clock=lambda: self.now)

    async def confirm(self, plan):
        self.reviews.append(plan)
        if self.pause:
            await self.pause.wait()
        return self.allow

    async def inspect(self, actor, change):
        if not self.authorized or actor != ACTOR:
            raise Refused
        return self.state[change.target]

    async def apply(self, actor, step):
        assert await self.inspect(actor, step.change) == step.before
        if self.failure and step.change == TWO:
            raise self.failure
        self.changes.append(step.change)
        after = replace(
            step.before,
            revision=str(int(step.before.revision) + 1),
            inverse=step.change if step.reversible else None,
        )
        self.state[step.change.target] = after
        return after


def test_confirmation_is_bound_to_session_and_cannot_be_replayed():
    async def scenario():
        fixture = Fixture()
        engine = fixture.engine()
        fixture.pause = asyncio.Event()
        plan = await engine.preview((ONE,))
        with pytest.raises(Refused):
            await fixture.engine().execute(plan.id)
        first = asyncio.create_task(engine.execute(plan.id))
        await asyncio.sleep(0)
        assert fixture.reviews == [plan] and not fixture.changes
        with pytest.raises(Refused):
            await engine.execute(plan.id)
        fixture.pause.set()
        assert (await first).outcome == Outcome.COMPLETE
        assert fixture.changes == [ONE]
        with pytest.raises(Refused):
            await engine.execute(plan.id)
        assert "private" not in str(engine.history)
        assert str(ACTOR.owner) not in str(engine.history)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        ("deny", Outcome.DENIED),
        ("expired", Outcome.EXPIRED),
        ("revoke", Outcome.DENIED),
        ("disconnect", Outcome.DENIED),
        ("modified", Outcome.STALE),
    ],
)
def test_pending_review_must_still_be_valid(event, expected):
    async def scenario():
        fixture = Fixture()
        engine = fixture.engine()
        fixture.pause = asyncio.Event()
        plan = await engine.preview((ONE,))
        task = asyncio.create_task(engine.execute(plan.id))
        await asyncio.sleep(0)
        if event == "deny":
            fixture.allow = False
        elif event == "expired":
            fixture.now = 120
        elif event == "revoke":
            fixture.authorized = False
        elif event == "disconnect":
            engine.invalidate()
        else:
            fixture.state[ONE.target] = replace(fixture.state[ONE.target], content_digest="changed")
        fixture.pause.set()
        assert (await task).outcome == expected
        assert not fixture.changes

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("error", "expected"),
    [(TimeoutError("private backend error"), Outcome.UNCERTAIN), (Refused(), Outcome.FAILED)],
)
def test_partial_failure_stops_without_automatic_retry_or_undo(error, expected):
    async def scenario():
        fixture = Fixture()
        fixture.failure = error
        engine = fixture.engine()
        plan = await engine.preview((ONE, TWO))
        result = await engine.execute(plan.id)
        assert result.partial and result.completed == 1 and result.outcome == expected
        assert fixture.changes == [ONE]
        assert "private" not in str(engine.history)
        with pytest.raises(Refused):
            await engine.preview_undo(plan.id)
        with pytest.raises(Refused):
            await engine.execute(plan.id)

    asyncio.run(scenario())


def test_undo_is_an_independent_conditional_change():
    async def scenario():
        fixture = Fixture()
        engine = fixture.engine()
        plan = await engine.preview((ONE, TWO))
        await engine.execute(plan.id)
        undo = await engine.preview_undo(plan.id)
        assert undo.id != plan.id and undo.undo_of == plan.id
        assert fixture.changes == [ONE, TWO]
        assert (await engine.execute(undo.id)).outcome == Outcome.COMPLETE
        assert fixture.reviews == [plan, undo]
        assert fixture.changes[2:] == [
            replace(change, arguments=b"old name") for change in (TWO, ONE)
        ]
        second = await engine.preview((ONE,))
        await engine.execute(second.id)
        fixture.state[ONE.target] = replace(fixture.state[ONE.target], revision="unrelated")
        with pytest.raises(Refused):
            await engine.preview_undo(second.id)

    asyncio.run(scenario())


def test_unsupported_cleanup_is_never_implied():
    async def scenario():
        fixture = Fixture()
        engine = fixture.engine()
        with pytest.raises(Refused):
            await engine.preview((ONE, ONE))
        with pytest.raises(Refused):
            await engine.preview((replace(ONE, action=Action.SAVE_VERSION),))
        fixture.state[ONE.target] = State("0", "digest")
        plan = await engine.preview((replace(ONE, action=Action.SAVE_VERSION),))
        assert not plan.steps[0].reversible
        await engine.execute(plan.id)
        with pytest.raises(Refused):
            await engine.preview_undo(plan.id)

    asyncio.run(scenario())
