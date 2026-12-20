import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from sunhive_immich.adapters.curation import measure, register_curation
from sunhive_immich.adapters.demo import OWNER, Demo, scene
from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.mcp_server import server
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.curation import (
    analyze,
    compare,
    details,
    plan_events,
    recommend,
    statistics,
)
from sunhive_immich.application.processing import Processor
from sunhive_immich.domain.curation import Frame, Sample
from sunhive_immich.domain.photos import Asset, Label, Query, Scope, Unavailable


def photo(n):
    return Asset(
        UUID(int=n),
        OWNER,
        datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=n),
        "IMAGE",
        "timeline",
        False,
        False,
        False,
        False,
        stack=UUID(int=300),
    )


def frame(n, color):
    return Frame(
        n,
        photo(n),
        Sample.measure(bytes([color]) * 32, bytes([color]) * 192, bytes([color]) * 4096),
    )


def test_sample_and_separate_candidate_groups():
    a, b, c, d = frame(1, 120), frame(2, 120), frame(3, 123), frame(4, 240)
    assert a.sample.sharpness == 0
    assert measure(scene(0, False)).sharpness > 0
    assert frame(1, 255).sample.clipped == 1
    for data in (b"bad", scene(1, True)):
        with pytest.raises(Unavailable):
            measure(data)
    c = replace(c, asset=replace(c.asset, favorite=True))
    result = compare([a, b, c, d])
    assert result["identical_thumbnail_bytes"] == [[1, 2]]
    assert [pair["numbers"] for pair in result["near_thumbnail_pairs"]] == [[1, 3], [2, 3]]
    assert result["bursts"][0]["suggested"] == 3
    assert result["originals_verified"] is False
    plan = recommend([a, b, c, d], 4, per_page=1)
    assert plan["cover"] == 3
    assert plan["pages"] == [{"page": 1, "numbers": [3]}, {"page": 2, "numbers": [4]}]
    assert recommend([], 1, per_page=1)["cover"] is None


def test_variety_and_chronological_order():
    a, b, c = frame(1, 100), frame(2, 126), frame(3, 156)
    a = replace(a, asset=replace(a.asset, city="Sunny", taken=a.asset.taken + timedelta(days=1)))
    b = replace(b, asset=replace(b.asset, city="Rainy"))
    c = replace(c, asset=replace(c.asset, city="Sunny", favorite=True))
    plan = recommend([a, b, c], 3, per_page=2)
    assert [row["number"] for row in plan["highlights"]] == [3, 2, 1]
    assert plan["pages"][0]["numbers"] == [2, 3]


def test_detail_privacy_event_boundary_and_unknown_size():
    a = replace(photo(1), live_photo=UUID(int=400), tags=(Label(UUID(int=2), "Sunny"),), size=100)
    b = replace(photo(2), taken=a.taken + timedelta(hours=2))
    c = replace(photo(3), taken=b.taken + timedelta(hours=2, seconds=1))
    detail = details([a], 1)
    for value in (a.owner, a.live_photo, a.stack):
        assert str(value) not in str(detail)
    with pytest.raises(Unavailable):
        details([a], 0)
    events = plan_events([c, b, a], 2)["events"]
    assert [row["numbers"] for row in events] == [[3, 2], [1]]
    assert events[0]["suggested_labels"] == ["Sunny"]
    assert statistics([a, b, c], "lens")["groups"] == [
        {"label": None, "numbers": [1, 2, 3], "known_bytes": 100, "count": 3, "unknown_sizes": 2}
    ]


def test_recheck_before_releasing_measurements():
    async def scenario():
        demo = Demo()
        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(demo)
        ) as client:
            browse = Browse(Immich(client), Renderer(), Scope(OWNER))
            page = await browse.search(Query(limit=1))

            def revoke(data):
                for row in demo.rows:
                    row["isTrashed"] = True
                return measure(data)

            with pytest.raises(Unavailable):
                await analyze(browse, page["sheet"], revoke)

    asyncio.run(scenario())


def test_synthetic_mcp_round_trip():
    async def scenario():
        def extensions(app, current, bounded, read, drafts):
            register_curation(app, current, bounded, read)

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(Demo())
        ) as client:
            renderer = Renderer()
            app = server(
                Browse(Immich(client), renderer, Scope(OWNER)),
                processor=Processor(renderer),
                extensions=extensions,
            )
            async with create_connected_server_and_client_session(app) as session:
                page = (await session.call_tool("search_photos", {"limit": 2})).structuredContent
                for name, args, key in [
                    ("asset_details", {"number": 1}, "taken"),
                    ("library_statistics", {"group_by": "city"}, "groups"),
                    ("curation_compare", {}, "measurements"),
                    ("curation_events", {}, "events"),
                    ("curation_highlights", {}, "highlights"),
                    ("curation_book", {"per_page": 2}, "pages"),
                ]:
                    result = await session.call_tool(name, {"sheet": page["sheet"], **args})
                    assert not result.isError and key in result.structuredContent, result.content
                for args in ({"sheet": "unknown"}, {"sheet": page["sheet"], "limit": 0}):
                    assert (await session.call_tool("curation_book", args)).isError

    asyncio.run(scenario())
