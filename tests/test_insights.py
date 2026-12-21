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


def test_server_ranks_before_sampling_and_size_checks_use_current_values():
    class RankedLibrary(Library):
        async def search(self, query, cursor):
            assert (
                query.minimum_bytes == 300 and query.sort == "desc" and query.sort_field == "size"
            )
            return await super().search(query, cursor)

    async def run():
        browse = Browse(RankedLibrary(), None, Scope(OWNER))
        result = await Insights.ranked(browse, Query(minimum_bytes=300), 4, 100, 100)
        assert result["largest"] == [{"id": str(UUID(int=3)), "bytes": 300}]
        assert result["ordering"] == "size descending"
        with pytest.raises(Unavailable):
            await Insights.ranked(browse, Query(), 4, 0, 101)

    asyncio.run(run())


def test_activity_defaults_offsets_and_missing_dates():
    item = replace(asset(2), uploaded=datetime.fromisoformat("2025-01-01T00:30:00Z"))
    scan = Insights([item, asset(3)], True)
    end = date(2025, 1, 1)
    start, _ = Insights.period(None, end, "UTC")
    assert (end - start).days == 364
    report = scan.activity("upload", "America/New_York", start, end)
    assert report["interval"] == "month" and report["buckets"] == {"2024-12": 1}
    assert report["unknown_dates"] == 1 and report["busiest_count"] == 1
    taken = scan.activity("taken", "UTC", date(2024, 3, 1), date(2024, 3, 31))
    assert taken["buckets"] == {"2024-03-01": 2} and taken["interval"] == "day"


def test_folder_policy_and_disambiguated_locations():
    async def run():
        library = Library()
        for n, state in ((2, "East"), (3, "West")):
            library.rows[UUID(int=n)] = replace(
                asset(n), state=state, country="Demo", directory=f"/private/{state}/Scenes"
            )
        for full in (False, True):
            scan = await Insights.read(
                Browse(library, None, Scope(OWNER, full_folders=full)), Query(), 4
            )
            places = scan.groups("city", "bay", 10)
            assert [row["state"] for row in places["groups"]] == ["East", "West"]
            folders = scan.groups("folder", "scene", 10)
            assert ("/private/" in str(folders)) is full
            assert len(folders["groups"]) == (2 if full else 1)
            overview = scan.overview(include_lists=True)
            assert overview["states"] == {"East": 1, "West": 1}
            assert overview["tags"] == 1 and overview["lists"]["tags"]["matches"][0]["count"] == 2
            assert overview["country_count"] == 1 and overview["bytes_by_type"]["IMAGE"] == 500

    asyncio.run(run())


def test_report_continuation_uses_same_query_and_rechecks_identity():
    async def run():
        lib = Library()
        browse = Browse(lib, None, Scope(OWNER))
        first = await Insights.read(browse, Query(), 1)
        assert first.continuation and not first.complete
        with pytest.raises(Unavailable):
            await Insights.read(browse, Query(favorites=True), 1, first.continuation)
        with pytest.raises(Unavailable):
            await Insights.read(Browse(lib, None, Scope(OWNER)), Query(), 1, first.continuation)
        last = await Insights.read(browse, Query(), 1, first.continuation)
        assert not last.complete and not last.continuation and last.resumed
        assert {a.id.int for a in last.items} == {2, 3}

    asyncio.run(run())
