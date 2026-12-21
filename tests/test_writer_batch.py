"""Single-use ordered approval and failure receipts with a generated writer."""

import asyncio
from uuid import uuid4

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from sunhive_immich.adapters.organization import register_operations
from sunhive_immich.application.operations import Operations
from sunhive_immich.application.writes import Writer
from sunhive_immich.domain.operations import Actor, Refused
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.writes import Intent

GRANTS = frozenset({"asset.update"})
A, B, C = uuid4(), uuid4(), uuid4()


class Provider:
    grants = {"favorite": GRANTS, "rating": GRANTS, "trash": frozenset({"asset.delete"})}

    def __init__(self, effect="complete"):
        self.effect = effect
        self.calls = []
        self.reviews = 0

    async def require(self, grants):
        assert grants == GRANTS

    async def confirm(self, plan):
        assert [s.change.target for s in plan.steps] == [A, B, C]
        self.reviews += 1
        return self.effect != "denied"

    async def inspect(self, intent):
        if self.reviews and intent.target == B and self.effect == "stale":
            return "changed"
        return "prior"

    async def apply(self, intent):
        assert self.reviews == 1
        self.calls.append(intent.target)
        if intent.target == B and self.effect == "uncertain":
            raise Unavailable
        return {"asset_id": str(intent.target)}

    def build(self, batch=True, scopes=GRANTS):
        actor = Actor(uuid4(), uuid4())
        enabled = {"favorite", "rating", "trash"}
        if batch:
            enabled.add("metadata_batch")
        writer = Writer(actor, (self,), frozenset(enabled), self.require)
        app = FastMCP()
        register_operations(app, Operations(actor, writer, self), writer=writer, scopes=scopes)
        return app, writer


@pytest.mark.parametrize(
    "effect,calls,states",
    [
        ("complete", [A, B, C], ["verified"] * 3),
        ("stale", [A], ["verified", "stale", "not_attempted"]),
        ("denied", [], ["denied", "not_attempted", "not_attempted"]),
        ("uncertain", [A, B], ["verified", "uncertain", "not_attempted"]),
    ],
)
def test_batch_review_and_redacted_receipt(effect, calls, states):
    async def run():
        provider = Provider(effect)
        app, writer = provider.build()
        async with create_connected_server_and_client_session(app) as client:
            edits = [
                {"action": "favorite", "target": str(A), "value": "true"},
                {"action": "rating", "target": str(B), "value": "2"},
                {"action": "favorite", "target": str(C), "value": "false"},
            ]
            preview = await client.call_tool("operation_batch_preview", {"edits": edits})
            assert not preview.isError, preview.content
            plan = preview.structuredContent
            assert not plan["atomic"] and len(plan["changes"]) == 3
            assert not provider.reviews and not provider.calls
            args = {"plan_id": plan["plan_id"]}
            receipt = (await client.call_tool("operation_execute", args)).structuredContent
            assert receipt["outcome"] == effect and provider.calls == calls
            assert receipt["completed"] == states.count("verified")
            assert receipt["partial"] == (effect in {"stale", "uncertain"})
            assert [r["outcome"] for r in receipt["items"]] == states
            assert str(A) not in str(receipt)
            assert (await client.call_tool("operation_execute", args)).isError
            assert provider.reviews == 1
            if effect == "uncertain":
                with pytest.raises(Refused):
                    writer.stage(Intent("favorite", A, value="false"))

    asyncio.run(run())


def test_batch_gate_and_invalid_actions():
    async def run():
        provider = Provider()
        for app, _ in (provider.build(False), provider.build(scopes=frozenset())):
            assert "operation_batch_preview" not in {t.name for t in await app.list_tools()}
        _, writer = provider.build()
        first = Intent("favorite", A, value="true")
        for batch in [
            (first,),
            (first, first),
            (first, Intent("trash", B)),
            (first, Intent("caption", B, value="test")),
            (first, Intent("rating", B, ids=(C,), value="1")),
            tuple(Intent("rating", uuid4(), value="1") for _ in range(26)),
        ]:
            with pytest.raises(Refused):
                writer.stage_batch(batch)
        assert not provider.calls and not provider.reviews

    asyncio.run(run())


def test_large_batch_is_bounded_by_local_configuration():
    actor = Actor(uuid4(), uuid4())
    provider = Provider()
    args = (actor, (provider,), frozenset({"metadata_batch", "rating"}), provider.require)
    writer = Writer(*args, batch_limit=200)
    edits = tuple(Intent("rating", uuid4(), value="2") for _ in range(200))
    with pytest.raises(Refused):
        writer.stage_batch((*edits, Intent("rating", uuid4(), value="3")))
    assert len(writer.stage_batch(edits)) == 200
    with pytest.raises(Refused):
        Writer(*args, batch_limit=201)
