import asyncio
import json
from dataclasses import replace
from uuid import UUID

import httpx
import pytest

from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.browse import Browse
from sunhive_immich.domain.photos import Query, Scope, Unavailable


def test_visibility_and_revocation():
    async def scenario():
        api = Demo()
        for row, visibility in zip(api.rows[:3], ["archive", "hidden", "locked"], strict=True):
            row["visibility"] = visibility
        api.rows[3]["ownerId"] = str(UUID(int=4, version=4))
        api.rows[4]["isTrashed"] = True
        api.rows[5]["isOffline"] = True
        api.rows[6]["isArchived"] = True
        api.rows[8]["originalFileName"] = "private.jpg"
        excluded = UUID(api.rows[7]["id"])
        requests = []

        def capture(req):
            requests.append(str(req.url))
            return api(req)

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(capture)
        ) as client:
            app = Browse(Immich(client), Renderer(), Scope(OWNER, frozenset([excluded])))
            page = await app.search(Query(limit=10))
            assert [x["id"] for x in page["items"]] == [r["id"] for r in api.rows[8:]]
            assert "private" not in json.dumps(page)
            await app.image(page["sheet"])
            await app.image(page["sheet"], 1)
            assert sum("size=thumbnail" in url for url in requests) == 2
            assert sum("size=preview" in url for url in requests) == 1
            assert not any("original" in url or "fullsize" in url for url in requests)
            api.rows[8]["visibility"] = "locked"
            for index in (None, 0, 1, 3):
                with pytest.raises(Unavailable):
                    await app.image(page["sheet"], index)
            assert sum("/thumbnail" in url for url in requests) == 3

    asyncio.run(scenario())


def test_opaque_pagination():
    async def scenario():
        api = Demo()
        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(api)
        ) as client:
            app = Browse(Immich(client), Renderer(), Scope(OWNER))
            query = Query(limit=3)
            first = await app.search(query)
            key = first["sheet"]
            assert key != "3"
            second = await app.search(query, key)
            assert not {r["id"] for r in first["items"]} & {r["id"] for r in second["items"]}
            for invalid in (Query(limit=4), Query(text="sunset"), Query(unfiled=True)):
                with pytest.raises(Unavailable):
                    await app.search(invalid, key)
            app.pages[key] = replace(app.pages[key], expires=0)
            with pytest.raises(Unavailable):
                await app.image(key)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(302, headers={"Location": "https://example.invalid/original"}),
        httpx.Response(403),
        httpx.Response(429),
        httpx.Response(500),
        httpx.Response(200, content=b"x" * 300001, headers={"Content-Type": "image/jpeg"}),
        httpx.Response(200, content=b"bad", headers={"Content-Type": "text/html"}),
    ],
)
def test_rendition_rejects_unsafe_responses(response):
    async def scenario():
        calls = []

        def handle(req):
            calls.append(req)
            return response

        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/",
            transport=httpx.MockTransport(handle),
            follow_redirects=True,
        ) as client:
            with pytest.raises(Unavailable):
                await Immich(client).rendition(OWNER, preview=False)
            assert len(calls) == 1

    asyncio.run(scenario())


def test_missing_visibility_fails_closed():
    async def scenario():
        api = Demo()
        del api.rows[0]["visibility"]
        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(api)
        ) as client:
            with pytest.raises(Unavailable):
                await Immich(client).search(Query(), None)

    asyncio.run(scenario())
