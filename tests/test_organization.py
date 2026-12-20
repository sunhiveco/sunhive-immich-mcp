import asyncio
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from mcp.server.fastmcp import FastMCP

from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.organization import TerminalReviewer, register_organization
from sunhive_immich.adapters.organization_store import GeneratedStore
from sunhive_immich.application.operations import Operations
from sunhive_immich.application.organization import Organization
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
        change = Organization(store).propose(action, ids, value)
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
    Organization(store).propose(Edit.PERSON, ids, "Renamed", person)
    with pytest.raises(Refused):
        Organization(store).propose(Edit.PERSON, ids[:-1], "Renamed", person)
    for action, value in [
        (Edit.TAKEN, "2026-01-01"),
        (Edit.LOCATION, "NaN,80"),
        (Edit.RATING, "0"),
        (Edit.RESTORE, ""),
    ]:
        with pytest.raises(Refused):
            Organization(store).propose(action, ids, value)
    rows[0]["ownerId"] = str(uuid4())
    with pytest.raises(Refused):
        Organization(store).propose(Edit.CAPTION, ids, "test")


def test_mcp_without_terminal_is_denied(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError

    async def run():
        app = FastMCP()
        demo = Demo()
        actor = Actor(OWNER, uuid4())
        store = GeneratedStore(demo.rows, actor)
        ops = Operations(actor, store, TerminalReviewer())
        register_organization(app, Organization(store), ops, store.view)
        assert {t.name for t in await app.list_tools()} >= {
            "organization_inspect",
            "operation_preview",
            "operation_execute",
            "operation_status",
            "operation_undo",
        }
        plan = await ops.preview(
            (Organization(store).propose(Edit.TRASH, [UUID(demo.rows[0]["id"])]),)
        )
        monkeypatch.setattr("sunhive_immich.adapters.organization.open", unavailable, raising=False)
        assert (await ops.execute(plan.id)).outcome == Outcome.DENIED
        assert not demo.rows[0]["isTrashed"]

    asyncio.run(run())


def test_forged_patch_and_wrong_session_cannot_be_reviewed():
    from dataclasses import replace

    async def run():
        demo = Demo()
        actor = Actor(OWNER, uuid4())
        store = GeneratedStore(demo.rows, actor)
        change = Organization(store).propose(Edit.TRASH, [UUID(demo.rows[0]["id"])])
        with pytest.raises(Refused):
            await store.inspect(actor, replace(change))
        with pytest.raises(Refused):
            await store.inspect(Actor(OWNER, uuid4()), change)
        assert not demo.rows[0]["isTrashed"]

    asyncio.run(run())


def test_organization_view_revalidates_scope_and_returns_detached_data():
    demo = Demo()
    store = GeneratedStore(demo.rows, Actor(OWNER, uuid4()))
    view = store.view()
    view[0]["exifInfo"].clear()
    assert demo.rows[0]["exifInfo"]
    demo.rows[1]["albums"][0]["shared"] = True
    with pytest.raises(Refused):
        store.view()


def test_cover_must_be_reassigned_before_removing_member():
    async def run():
        demo = Demo()
        actor = Actor(OWNER, uuid4())
        store = GeneratedStore(demo.rows, actor)
        organization = Organization(store)
        ops = Operations(actor, store, Reviewer())
        album = demo.rows[1]["albums"][0]
        ids = [UUID(row["id"]) for row in demo.rows if album in row["albums"]]
        aid = UUID(album["id"])
        change = organization.propose(Edit.COVER, ids, str(ids[0]), aid)
        plan = await ops.preview((change,))
        assert (await ops.execute(plan.id)).outcome == Outcome.COMPLETE
        with pytest.raises(Refused):
            organization.propose(Edit.REMOVE_ALBUM, [ids[0]], related=aid)
        organization.propose(Edit.REMOVE_ALBUM, [ids[1]], related=aid)

    asyncio.run(run())
