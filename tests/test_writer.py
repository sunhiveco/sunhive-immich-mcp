"""Generated responses exercise the same writer, registry and approval path as stdio."""

import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.immich import PILOT
from sunhive_immich.adapters.profile import WriterProfile
from sunhive_immich.adapters.restricted import _allowed
from sunhive_immich.bootstrap import writer_server
from sunhive_immich.domain.photos import Unavailable


class Account:
    def __init__(self, admin=True):
        self.admin = admin
        self.demo = Demo()
        self.row = self.demo.rows[0]
        self.row["albums"] = []
        self.grants = set(PILOT) | {"asset.update"}
        self.writes = 0
        self.reviews = 0
        self.key_id = str(uuid4())
        self.effect = "allow"

    def handle(self, req):
        assert _allowed(req, httpx.URL("https://demo.invalid/"), writer=True)
        path = req.url.path
        if path == "/api/api-keys/me":
            return httpx.Response(200, json={"permissions": sorted(self.grants), "id": self.key_id})
        if path == "/api/users/me":
            return httpx.Response(200, json={"isAdmin": self.admin, "id": str(OWNER)})
        if req.method == "PATCH":
            assert path == "/api/assets/" + self.row["id"]
            assert self.reviews == 1
            self.writes += 1
            self.row.update(json.loads(req.content))
            if self.effect == "timeout":
                raise httpx.ReadTimeout("lost")
            return httpx.Response(200, json=self.row)
        return self.demo(req)

    async def confirm(self, plan):
        self.reviews += 1
        if self.effect == "revoke":
            self.grants.discard("asset.update")
        if self.effect == "stale":
            self.row["isFavorite"] = False
        return self.effect != "deny"


def profile(admin=True):
    return WriterProfile.parse(
        (
            f'host="photos.example.invalid"\nowner="{OWNER}"\nkey_file="/private/key"\nallow_admin={str(admin).lower()}\n[writer]\nowned_library=true\nactions=["favorite"]\nrenderer_image="sha256:{"a" * 64}"\n'
        ).encode()
    )


@pytest.mark.parametrize(
    "admin,grant,effect,expected",
    [
        (True, True, "allow", "complete"),
        (False, True, "allow", "complete"),
        (False, False, "allow", "hidden"),
        (True, False, "allow", "hidden"),
        (True, True, "revoke", "revoked"),
        (True, True, "stale", "stale"),
        (True, True, "deny", "denied"),
        (True, True, "timeout", "uncertain"),
    ],
)
def test_owned_account_writer(admin, grant, effect, expected):
    async def scenario():
        a = Account(admin)
        a.effect = effect
        if not grant:
            a.grants.remove("asset.update")
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(a.handle), base_url="https://demo.invalid/api/"
        ) as client:
            app = await writer_server(client, profile(admin), a)
            async with create_connected_server_and_client_session(app) as session:
                actions = (await session.call_tool("operation_actions", {})).structuredContent
                assert actions["actions"] == (["favorite"] if grant else [])
                args = {"target": a.row["id"], "action": "favorite", "value": "false"}
                assert (
                    await session.call_tool("operation_preview", {**args, "action": "trash"})
                ).isError
                plan = await session.call_tool("operation_preview", args)
                assert a.writes == 0
                if expected == "hidden":
                    assert plan.isError and not a.reviews
                    return
                assert not plan.isError, plan.content
                execute = {"plan_id": plan.structuredContent["plan_id"]}
                done = await session.call_tool("operation_execute", execute)
                if expected == "revoked":
                    assert done.isError
                else:
                    assert done.structuredContent["outcome"] == expected
                assert (await session.call_tool("operation_execute", execute)).isError
                assert a.writes == int(expected in ("complete", "uncertain"))
                if expected == "uncertain":
                    assert (await session.call_tool("operation_preview", args)).isError

    asyncio.run(scenario())


def test_admin_requires_opt_in_and_rejects_all():
    async def scenario():
        a = Account()
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(a.handle), base_url="https://demo.invalid/api/"
        ) as client:
            with pytest.raises(Unavailable):
                await writer_server(client, profile(False), a)
            a.grants.add("all")
            with pytest.raises(Unavailable):
                await writer_server(client, profile(), a)
        assert not a.writes

    asyncio.run(scenario())


@pytest.mark.parametrize("revoke_on_review", [False, True])
def test_remote_metadata_tools_require_management_grant_after_review(revoke_on_review):
    async def scenario():
        account = Account(admin=False)
        enabled = False

        async def authorize():
            if not enabled:
                raise Unavailable

        class Reviewer:
            async def confirm(self, plan):
                nonlocal enabled
                await account.confirm(plan)
                enabled = not revoke_on_review
                return True

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(account.handle), base_url="https://demo.invalid/api/"
        ) as client:
            app = await writer_server(
                client,
                profile(False),
                Reviewer(),
                edit_only=True,
                remote_edits=False,
                remote_groups=frozenset({"metadata"}),
                authorize_manage=authorize,
            )
            async with create_connected_server_and_client_session(app) as session:
                args = {"target": account.row["id"], "action": "favorite", "value": "false"}
                tools = {tool.name for tool in (await session.list_tools()).tools}
                assert "asset_preview" in tools and "operation_preview" not in tools
                assert (await session.call_tool("operation_preview", args)).isError
                enabled = True
                tools = {tool.name for tool in (await session.list_tools()).tools}
                assert "operation_preview" in tools
                assert "edit_prepare" not in tools and "album_list" not in tools
                assert (
                    await session.call_tool(
                        "operation_preview", {"action": "album_create", "value": "Trip"}
                    )
                ).isError
                plan = await session.call_tool("operation_preview", args)
                assert not plan.isError
                result = await session.call_tool(
                    "operation_execute", {"plan_id": plan.structuredContent["plan_id"]}
                )
                if revoke_on_review:
                    assert result.isError
                else:
                    assert result.structuredContent["outcome"] == "complete"
                assert account.reviews == 1 and account.writes == int(not revoke_on_review)

    asyncio.run(scenario())


def test_writer_transport_has_no_hard_delete_or_admin_routes():
    origin = httpx.URL("https://demo.invalid/")
    uid = str(uuid4())
    for method, path in (
        ("PATCH", "assets/" + uid),
        ("POST", "albums"),
        ("GET", "assets/" + uid + "/original"),
    ):
        request = httpx.Request(method, origin.join("api/" + path))
        assert not _allowed(request, origin)
        assert _allowed(request, origin, writer=True)
    for path in ("users", "admin/users", "trash", "assets/" + uid + "?key=x"):
        assert not _allowed(
            httpx.Request("DELETE", origin.join("api/" + path)), origin, writer=True
        )
    for value in (False, True, 0, None):
        req = httpx.Request(
            "DELETE", origin.join("api/assets"), json={"force": value, "ids": [uid]}
        )
        assert _allowed(req, origin, writer=True) is (value is False)
    assert not _allowed(
        httpx.Request("POST", "https://other.invalid/api/albums"), origin, writer=True
    )


@pytest.mark.parametrize(
    "extra",
    [
        "originals=true",
        "uploads=true",
        'album="00000000-0000-4000-8000-000000000001"',
        'downloads=true\ndirectory="relative"',
    ],
)
def test_writer_denies_incomplete_transfer_settings(extra):
    config = f'host="photos.example.invalid"\nowner="{OWNER}"\nkey_file="/private/key"\n[writer]\nowned_library=true\nactions=["favorite"]\nrenderer_image="sha256:{"a" * 64}"\n{extra}\n'
    with pytest.raises(Unavailable):
        WriterProfile.parse(config.encode())


def test_read_only_remote_link_exposes_only_browsing_tools():
    async def scenario():
        account = Account(admin=False)
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(account.handle), base_url="https://demo.invalid/api/"
        ) as client:
            app = await writer_server(
                client, profile(False), account, edit_only=True, remote_edits=False
            )
            async with create_connected_server_and_client_session(app) as session:
                assert {tool.name for tool in (await session.list_tools()).tools} == {
                    "search_photos",
                    "asset_lookup",
                    "asset_preview",
                    "asset_previews",
                    "asset_contact_sheet",
                }
        assert not account.writes

    asyncio.run(scenario())
