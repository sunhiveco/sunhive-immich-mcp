import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from sunhive_immich.adapters.credentials import read_secret
from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.immich import PILOT, Immich
from sunhive_immich.adapters.mcp_server import server
from sunhive_immich.adapters.patch_contract import AssetPatch
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.browse import Browse
from sunhive_immich.domain.dates import interval
from sunhive_immich.domain.photos import Query, Scope, Unavailable


def test_read_key(tmp_path):
    parent = tmp_path / "keys"
    parent.mkdir(mode=0o700)
    key = parent / "demo.key"
    key.write_text("synthetic-token\n")
    key.chmod(0o600)
    assert read_secret(key) == "synthetic-token"
    alias = parent / "alias"
    alias.symlink_to(key)
    with pytest.raises(Unavailable):
        read_secret(alias)
    key.chmod(0o644)
    with pytest.raises(Unavailable):
        read_secret(key)
    key.chmod(0o600)
    parent.chmod(0o755)
    with pytest.raises(Unavailable):
        read_secret(key)


@pytest.mark.parametrize("allow_admin", [False, True])
def test_key_permissions_fail_closed(allow_admin):
    async def scenario():
        for permissions in (
            ["all"],
            ["asset.read"],
            [*PILOT, "asset.update"],
            [*PILOT, "asset.upload"],
            [*PILOT, "asset.download"],
        ):

            def handle(request, values=permissions):
                assert request.url.path == "/api/api-keys/me"
                return httpx.Response(200, json={"permissions": values})

            async with httpx.AsyncClient(
                base_url="https://fixture.invalid/api/", transport=httpx.MockTransport(handle)
            ) as client:
                with pytest.raises(Unavailable):
                    await Immich(client, allow_admin=allow_admin).principal()

    asyncio.run(scenario())


def test_field_clear_is_distinct_from_omission():
    assert AssetPatch().fields() == {}
    assert AssetPatch(rating=None).fields() == {"rating": None}
    assert AssetPatch(isFavorite=False, rating=4).fields() == {"rating": 4, "isFavorite": False}
    with pytest.raises(ValueError):
        AssetPatch(rating=0)


def test_dst_interval_and_conflicts():
    now = datetime(2026, 3, 8, 16, tzinfo=UTC)
    lo, hi = interval(None, None, "today", "America/New_York", now=now)
    assert hi - lo == timedelta(hours=23)
    assert interval(None, None, "last_night", "UTC", now=now) == (
        datetime(2026, 3, 7, 18, tzinfo=UTC),
        datetime(2026, 3, 8, 6, tzinfo=UTC),
    )
    with pytest.raises(Unavailable):
        interval(None, None, "today", None)
    with pytest.raises(Unavailable):
        Query(text="sunset", sort="asc")


def test_allowed_excluded_album_precedence_and_legacy_fields():
    async def scenario():
        api = Demo()

        def handle(req):
            if req.method == "POST":
                spec = json.loads(req.content)
                assert not {"withDeleted", "page", "visibility", "order"}.intersection(spec)
            return api(req)

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(handle)
        ) as client:
            scope = Scope(
                OWNER,
                allowed_albums=frozenset([UUID(int=200, version=4)]),
                excluded_albums=frozenset([UUID(int=201, version=4)]),
            )
            app = Browse(Immich(client), Renderer(), scope)
            result = await app.search(Query(limit=10))
            assert {r["id"] for r in result["items"]} == {api.rows[i]["id"] for i in (1, 4, 7)}
            assert await app.count(Query()) == {"count": 3, "complete": True}
            with pytest.raises(Unavailable):
                await app.search(Query(reference=UUID(api.rows[8]["id"])))
            api.rows[1]["isTrashed"] = True
            with pytest.raises(Unavailable):
                await app.selection(result["sheet"])

    asyncio.run(scenario())


def test_missing_ai_is_not_silently_ignored():
    async def scenario():
        def handle(req):
            assert req.url.path == "/api/server/features"
            return httpx.Response(200, json={"smartSearch": False, "ocr": False})

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(handle)
        ) as client:
            app = Browse(Immich(client), Renderer(), Scope(OWNER))
            for query in (Query(text="lake"), Query(ocr="ticket")):
                with pytest.raises(Unavailable):
                    await app.search(query)

    asyncio.run(scenario())


def test_revoke_during_rendition_and_link_only_membership():
    async def scenario():
        demo = Demo()
        linked = False

        def serve(req):
            if req.url.path == "/api/albums" and req.url.params.get("id") and linked:
                assert req.url.params["isOwned"] == "true" and req.url.params["isShared"] == "false"
                return httpx.Response(200, json=[])
            if req.url.path.endswith("/thumbnail"):
                demo.rows[0]["visibility"] = "hidden"
            return demo(req)

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(serve)
        ) as client:
            app = Browse(Immich(client), Renderer(), Scope(OWNER))
            result = await app.search(Query(limit=3))
            linked = True
            with pytest.raises(Unavailable):
                await app.image(result["sheet"], 2)
            with pytest.raises(Unavailable):
                await app.image(result["sheet"], 1)
            assert (await app.search(Query(limit=10)))["count"] == 3

    asyncio.run(scenario())


def test_pilot_requires_identity_and_restricts_upstream_queries():
    async def scenario():
        demo = Demo()
        album = UUID(int=200, version=4)
        other = UUID(int=201, version=4)

        def invoke(req):
            if req.method == "POST":
                assert json.loads(req.content)["filter"]["albumIds"] == {"all": [str(album)]}
            return demo(req)

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(invoke)
        ) as client:
            api = Immich(client)
            approved = frozenset(UUID(row["id"]) for row in demo.rows)
            with pytest.raises(Unavailable):
                await Browse.pilot(api, Renderer(), OWNER, album, approved=frozenset())
            for expected, target in [(other, album), (OWNER, UUID(int=0))]:
                with pytest.raises(Unavailable):
                    await Browse.pilot(api, Renderer(), expected, target, approved=approved)
            app = await Browse.pilot(
                api, Renderer(), OWNER, album, approved=approved, excluded=frozenset([other])
            )
            assert (await app.count(Query()))["count"] == 3
            assert (await app.count(Query(folder="scenes")))["count"] == 3
            assert (await app.count(Query(folder="/synthetic/scenes")))["count"] == 0
            assert not (await app.search(Query(albums=(other,))))["items"]
            assert not (await app.search(Query(unfiled=True)))["items"]
            one = UUID(demo.rows[1]["id"])
            narrow = await Browse.pilot(api, Renderer(), OWNER, album, approved=frozenset([one]))
            assert (await narrow.count(Query()))["count"] == 1
            with pytest.raises(Unavailable):
                await narrow.search(Query(reference=UUID(demo.rows[4]["id"])))

    asyncio.run(scenario())


def test_video_poster_and_nullable_people():
    async def scenario():
        demo = Demo()
        demo.rows[0]["people"][0]["name"] = None
        demo.rows[0]["type"] = "VIDEO"
        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(demo)
        ) as client:
            app = Browse(Immich(client), Renderer(), Scope(OWNER))
            page = await app.search(Query(kind="VIDEO"))
            assert page["count"] == 1
            assert len((await app.selection(page["sheet"]))[0].people) == 1
            data = await app.image(page["sheet"], 1, thumbnail=True)
            assert app.dimensions(data) == (288, 192)

    asyncio.run(scenario())


@pytest.mark.parametrize("admin", [True, None, 0])
def test_admin_or_unknown_role_refused(admin):
    async def scenario():
        demo = Demo()

        def handle(req):
            if req.url.path.endswith("/users/me"):
                return httpx.Response(200, json={"id": str(OWNER), "isAdmin": admin})
            return demo(req)

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(handle)
        ) as client:
            with pytest.raises(Unavailable):
                await Immich(client).principal()

    asyncio.run(scenario())


def test_revoked_pilot_after_search_suppresses_output():
    async def scenario():
        demo = Demo()
        revoked = False

        def invoke(request):
            nonlocal revoked
            if request.method == "POST":
                revoked = True
            if request.url.path.endswith("/users/me") and revoked:
                return httpx.Response(200, json={"id": str(UUID(int=9)), "isAdmin": False})
            return demo(request)

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(invoke)
        ) as client:
            item = demo.rows[1]["id"]
            app = await Browse.pilot(
                Immich(client),
                Renderer(),
                OWNER,
                UUID(int=200, version=4),
                approved=frozenset([UUID(item)]),
            )
            async with create_connected_server_and_client_session(server(app)) as session:
                reply = await session.call_tool("search_photos", {})
                assert revoked and reply.isError and item not in str(reply)

    asyncio.run(scenario())
