import asyncio
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from mcp.server.fastmcp import FastMCP

from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.organization import TerminalReviewer, register_organization
from sunhive_immich.application.operations import Operations
from sunhive_immich.application.organization import GeneratedStore
from sunhive_immich.domain.operations import Actor, Outcome, Refused
from sunhive_immich.domain.organization import Edit


class Reviewer:
    async def confirm(self, plan):
        return True


@pytest.mark.parametrize(
    "action,value",
    [
        (Edit.TAKEN, "2022-03-04T10:20:30-04:00"),
        (Edit.SHIFT, "-3600"),
        (Edit.LOCATION, "20,-80"),
        (Edit.RATING, "1"),
        (Edit.TAG, "Trips/Coast"),
        (Edit.CAPTION, "Test"),
        (Edit.ARCHIVE, ""),
        (Edit.TRASH, ""),
        (Edit.STACK, ""),
        (Edit.CREATE_ALBUM, "Trip"),
        (Edit.FAVORITE, "false"),
    ],
)
def test_atomic_roundtrip(action, value):
    async def run():
        demo = Demo()
        before = deepcopy(demo.rows)
        actor = Actor(OWNER, uuid4())
        store = GeneratedStore(demo.rows, actor)
        ops = Operations(actor, store, Reviewer())
        ids = [UUID(r["id"]) for r in before[:2]]
        change = store.propose(action, ids, value)
        plan = await ops.preview((change,))
        stale = await ops.preview((change,))
        assert demo.rows == before
        assert (await ops.execute(plan.id)).outcome == Outcome.COMPLETE
        assert demo.rows != before and demo.rows[2:] == before[2:]
        assert (await ops.execute(stale.id)).outcome == Outcome.STALE
        undo = await ops.preview_undo(plan.id)
        assert demo.rows != before
        assert (await ops.execute(undo.id)).outcome == Outcome.COMPLETE
        assert demo.rows == before

    asyncio.run(run())


def test_relation_requires_every_member_and_unsafe_inputs_fail():
    rows = Demo().rows
    store = GeneratedStore(rows, Actor(OWNER, uuid4()))
    person = UUID(rows[0]["people"][0]["id"])
    ids = [UUID(r["id"]) for r in rows[::2]]
    store.propose(Edit.PERSON, ids, "Renamed", person)
    with pytest.raises(Refused):
        store.propose(Edit.PERSON, ids[:-1], "Renamed", person)
    for action, value in [
        (Edit.TAKEN, "2026-01-01"),
        (Edit.LOCATION, "NaN,80"),
        (Edit.RATING, "0"),
        (Edit.RESTORE, ""),
    ]:
        with pytest.raises(Refused):
            store.propose(action, ids, value)
    rows[0]["ownerId"] = str(uuid4())
    with pytest.raises(Refused):
        store.propose(Edit.CAPTION, ids, "test")


def test_mcp_without_terminal_is_denied(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError

    async def run():
        app = FastMCP()
        demo = Demo()
        register_organization(app, demo.rows, OWNER, TerminalReviewer())
        assert {t.name for t in await app.list_tools()} >= {
            "organization_inspect",
            "operation_preview",
            "operation_execute",
            "operation_status",
            "operation_undo",
        }
        actor = Actor(OWNER, uuid4())
        store = GeneratedStore(demo.rows, actor)
        ops = Operations(actor, store, TerminalReviewer())
        plan = await ops.preview((store.propose(Edit.TRASH, [UUID(demo.rows[0]["id"])]),))
        monkeypatch.setattr("sunhive_immich.adapters.organization.open", unavailable, raising=False)
        assert (await ops.execute(plan.id)).outcome == Outcome.DENIED
        assert not demo.rows[0]["isTrashed"]

    asyncio.run(run())
