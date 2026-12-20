import asyncio
from itertools import combinations
from uuid import UUID

import httpx
from mcp.shared.memory import create_connected_server_and_client_session

from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.immich import PILOT, Immich
from sunhive_immich.adapters.mcp_server import server
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.registry import DIAGNOSTIC, NAMES, Registry
from sunhive_immich.domain.access import Access, Read


def test_registry_intersection():
    async def flow():
        async def read():
            return Access(OWNER, False, granted, frozenset(), (UUID(int=2), frozenset(), ""))

        registry = Registry(read, OWNER)
        for count in range(len(Read) + 1):
            for subset in combinations(Read, count):
                granted = frozenset(subset)
                names = (await registry.evaluate()).available
                assert DIAGNOSTIC in names
                assert ("library_capabilities" in names) == (Read.ACCOUNT in granted)
                assert ("search_photos" in names) == (
                    {Read.ACCOUNT, Read.ASSET, Read.ALBUM} <= granted
                )
                assert ("asset_preview" in names) == (granted == frozenset(Read))
        for limited in (
            Registry(read, UUID(int=3)),
            Registry(read, OWNER, frozenset({"asset_preview"})),
        ):
            assert (await limited.evaluate()).available == {DIAGNOSTIC}

    asyncio.run(flow())


def test_revocation_and_partial_permissions():
    async def flow():
        grants = set(PILOT) | {"asset.delete"}
        revoke = False
        admin = False
        demo = Demo()

        def handle(request):
            if request.url.path == "/api/api-keys/me":
                return httpx.Response(
                    200, json={"permissions": sorted(grants), "id": str(UUID(int=123))}
                )
            if request.url.path == "/api/users/me":
                return httpx.Response(200, json={"id": str(OWNER), "isAdmin": admin})
            if revoke and request.method == "POST":
                grants.discard("asset.view")
            return demo(request)

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(handle)
        ) as client:
            library = Immich(client)
            scope = Browse.restricted_scope(
                OWNER,
                UUID(int=200, version=4),
                approved=frozenset(UUID(row["id"]) for row in demo.rows),
            )
            app = server(
                Browse(library, Renderer(), scope), registry=Registry(library.access, OWNER)
            )
            async with create_connected_server_and_client_session(app) as session:

                async def names():
                    return {t.name for t in (await session.list_tools()).tools}

                assert await names() == NAMES | {DIAGNOSTIC}
                result = await session.call_tool("search_photos", {"limit": 10})
                assert not result.isError, result.content
                args = {"sheet": result.structuredContent["sheet"], "number": 1}
                grants.remove("asset.view")
                assert "asset_preview" not in await names()
                assert (await session.call_tool("asset_preview", args)).isError
                grants.add("asset.view")
                assert "asset_preview" in await names()
                assert (await session.call_tool("asset_preview", args)).isError
                revoke = True
                assert (await session.call_tool("search_photos", {"limit": 10})).isError
                assert "asset.view" not in grants
                admin = True
                assert await names() == {DIAGNOSTIC}
                admin = False
                grants.add("all")
                assert await names() == {DIAGNOSTIC}
                report = (await session.call_tool(DIAGNOSTIC, {})).structuredContent
                assert report["writes"] is False and set(report["hidden"]) == NAMES
                assert str(OWNER) not in str(report) and "asset.delete" not in str(report)

    asyncio.run(flow())
