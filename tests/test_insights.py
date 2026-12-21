import asyncio
from dataclasses import replace
from datetime import date, datetime
from uuid import UUID

import pytest

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.insights import Insights
from sunhive_immich.domain.photos import Asset, Label, Page, Query, Scope, Unavailable

OWNER = UUID(int=1)
GROUP = UUID(int=20)


def asset(n):
    return Asset(
        UUID(int=n),
        OWNER,
        datetime.fromisoformat("2024-02-29T23:00:00-05:00"),
        "IMAGE",
        "timeline",
        False,
        False,
        False,
        False,
        city="Bay",
        folder="Scenes",
        size=n * 100,
        duplicate=GROUP,
        stack=GROUP,
        tags=(Label(UUID(int=99), "Spring"),),
    )


class Library:
    def __init__(self):
        self.rows = {a.id: a for a in map(asset, range(2, 9))}
        self.rows[UUID(int=4)] = replace(asset(4), owner=UUID(int=80), city="Private")
        self.rows[UUID(int=5)] = replace(asset(5), archived=True, folder="Hidden")
        self.pages = {None: ([2, 4], "one"), "one": ([2, 3, 5, 6], None)}
        self.calls = []

    async def search(self, query, cursor):
        assert query.limit == 25
        self.calls.append(cursor)
        ids, token = self.pages[cursor]
        return Page(tuple(self.rows[UUID(int=n)] for n in ids), token)

    async def lookup(self, uid):
        return self.rows[uid]

    async def albums(self, uid):
        return None if uid.int == 6 else ()


def test_scan_resolves_visible_cross_page_groups_without_leaking_hidden_members():
    async def run():
        library = Library()
        browse = Browse(library, None, Scope(OWNER))
        short = await Insights.read(browse, Query(), 1)
        overview = short.overview()
        assert not overview["complete"] and overview["scanned"] == 1
        assert overview["stacks"] == overview["duplicate_groups"] == []
        scan = await Insights.read(browse, Query(), 4)
        report = scan.overview(date(2028, 2, 29))
        expected = [str(UUID(int=i)) for i in (2, 3)]
        assert report["complete"] and report["count"] == 2
        assert report["stacks"] == report["duplicate_groups"] == [expected]
        assert report["cities"] == {"Bay": 2}
        assert report["folders"] == {"Scenes": 2}
        assert report["by_day"] == {"2024-02-29": 2} and report["memories"] == expected
        assert scan.storage(300, 2)["largest"] == [{"id": expected[1], "bytes": 300}]
        assert scan.lookup("tags", "spr")["matches"][0]["asset_ids"] == expected
        assert await browse.count(Query()) == {"count": 2, "complete": True}
        assert not browse.pages

    asyncio.run(run())


def test_unstable_scan_and_unbounded_requests_fail_closed():
    async def run():
        library = Library()
        library.pages.update({"one": ([3], "two"), "two": ([7], "one")})
        browse = Browse(library, None, Scope(OWNER))
        for query, pages in [(Query(), 0), (Query(), 5), (Query(random=True), 1), (Query(), 4)]:
            with pytest.raises(Unavailable):
                await Insights.read(browse, query, pages)
        assert library.calls == [None, "one", "two"]

    asyncio.run(run())


def test_lookup_is_ordered_atomic_and_rechecks_revocation():
    async def run():
        library = Library()
        browse = Browse(library, None, Scope(OWNER))
        first, second = UUID(int=3), UUID(int=2)
        for ids in [(), (first, first), (first, UUID(int=4)), (UUID(int=6),)]:
            with pytest.raises(Unavailable):
                await browse.lookup(ids)
        assert not browse.pages
        sheet = await browse.lookup((first, second))
        assert [r["id"] for r in sheet["items"]] == [str(first), str(second)]
        assert not sheet["more"]
        library.rows[first] = replace(library.rows[first], trashed=True)
        with pytest.raises(Unavailable):
            await browse.selection(sheet["sheet"])

    asyncio.run(run())


def test_insight_tools_validate_pages_and_return_fresh_sheet():
    from contextlib import asynccontextmanager

    from mcp.server.fastmcp import FastMCP
    from mcp.shared.memory import create_connected_server_and_client_session
    from mcp.types import ToolAnnotations

    from sunhive_immich.adapters.insights_tools import register_insights

    @asynccontextmanager
    async def bounded():
        yield

    async def run():
        app = FastMCP()
        browse = Browse(Library(), None, Scope(OWNER))
        register_insights(app, lambda: browse, bounded, ToolAnnotations(readOnlyHint=True))
        async with create_connected_server_and_client_session(app) as session:
            assert (await session.call_tool("library_overview", {"pages": 5})).isError
            overview = await session.call_tool("library_overview", {"pages": 1})
            assert not overview.structuredContent["complete"]
            sheet = await session.call_tool("asset_lookup", {"asset_ids": [str(UUID(int=2))]})
            assert sheet.structuredContent["count"] == 1

    asyncio.run(run())
