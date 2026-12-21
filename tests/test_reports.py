"""Generated account projections, edge permissions and worker formats."""

import asyncio
import io
from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from PIL import Image

from sunhive_immich.adapters.profile import PrefixProfile
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.adapters.v4.reports import AccountReports
from sunhive_immich.adapters.v4_search import request
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.processing import Processor
from sunhive_immich.application.reports import LibraryReports
from sunhive_immich.domain.collections import CatalogItem, CatalogPage
from sunhive_immich.domain.photos import Asset, Label, Query, Scope, Unavailable
from sunhive_immich.domain.processing import Grid

OWNER, ASSET, GROUP = uuid4(), uuid4(), uuid4()
ITEM = Asset(
    ASSET,
    OWNER,
    datetime.now(UTC),
    "IMAGE",
    "timeline",
    False,
    False,
    False,
    True,
    duplicate=GROUP,
    stack=GROUP,
    size=100,
)


def jpeg():
    data = io.BytesIO()
    Image.new("RGB", (160, 80), "yellow").save(data, format="JPEG")
    return data.getvalue()


class Fixture:
    owner = OWNER

    def __init__(self):
        self.identity = OWNER
        self.hidden = False
        self.members = (Label(GROUP, "Trip 1"),)
        self.scopes = {
            "person.read",
            "memory.read",
            "stack.read",
            "asset.statistics",
            "duplicate.read",
            "asset.read",
        }

    async def require(self, scopes):
        if not scopes <= self.scopes:
            raise Unavailable

    async def albums(self, uid):
        return self.members

    async def lookup(self, uid):
        return ITEM

    async def catalog(self, category, *, uid):
        return CatalogPage((CatalogItem(uid, "Test", hidden=self.hidden),), False)

    async def download(self, path, *, limit):
        return jpeg()

    async def request(self, method, path, **kwargs):
        row = {"id": str(ASSET)}
        group = {"id": str(GROUP), "assets": [row], "primaryAssetId": str(ASSET)}
        if path == "memories":
            return [{**group, "ownerId": str(self.identity)}]
        if path == "duplicates":
            return [{**group, "duplicateId": str(GROUP), "suggestedKeepAssetIds": [str(ASSET)]}]
        if path == "stacks/" + str(GROUP):
            return group
        if path == "stacks":
            return [group]
        if path == "search/statistics":
            assert kwargs["body"]["filter"]["visibility"] == {"eq": "timeline"}
            return {"total": 19}
        if path == "timeline/buckets":
            return [
                {"timeBucket": "2023-04-01", "count": 2},
                {"timeBucket": "2023-05-01", "count": 1},
            ]
        if path.endswith("/ocr"):
            return [{"assetId": str(ASSET), "text": "generated"}]
        if path.endswith("/metadata"):
            return [{"key": "example", "value": {"count": 1}}]
        if path == "assets/" + str(ASSET):
            return {
                **row,
                "ownerId": str(self.identity),
                "originalFileName": "example.jpg",
                "exifInfo": {"latitude": 2},
            }
        raise AssertionError(path)


def test_reports_check_scope_and_cross_references():
    async def run():
        fixture = Fixture()
        browse = Browse(fixture, Renderer(), Scope(OWNER))
        service = LibraryReports(lambda: browse, AccountReports(fixture), fixture)
        assert (await service.counts(Query(), "year", 2023))["groups"] == {"2023": 3}
        assert (await service.counts(Query(), "total", None))["count"] == 19
        for invalid in (Query(city="Bay"), Query(visibility="hidden"), Query(random=True)):
            with pytest.raises(Unavailable):
                await service.counts(invalid, "month", None)
        for dup in (True, False):
            data = await service.groups(
                duplicates=dup, asset=None if dup else ASSET, limit=3, offset=0, sort="copies"
            )
            assert data["groups"][0]["keep"] == [str(ASSET)]
        assert (await service.memories(date.today(), 1, 1))[0]["selection"]["count"] == 1
        assert (await service.private(ASSET, True, True))["ocr"] == ("generated",)
        assert (await service.face(GROUP)).startswith(b"\xff\xd8")
        fixture.hidden = True
        with pytest.raises(Unavailable):
            await service.face(GROUP)
        fixture.identity = uuid4()
        with pytest.raises(Unavailable):
            await service.private(ASSET, True, True)
        with pytest.raises(Unavailable):
            await service.memories(date.today(), 1, 1)
        fixture.members = None
        with pytest.raises(Unavailable):
            await service.groups(duplicates=True, asset=None, limit=2, offset=0, sort="copies")
        fixture.scopes.clear()
        with pytest.raises(Unavailable):
            await service.counts(Query(), "total", None)

    asyncio.run(run())


def test_album_prefix_revocation_and_private_visibility():
    raw = f'host="example.invalid"\nowner="{OWNER}"\nkey_file="/private/key"\nrenderer_image="sha256:{"0" * 64}"\n'
    for bad in ("[]", '[""]', '["*"]', '[" "]'):
        with pytest.raises(Unavailable):
            PrefixProfile.parse((raw + "prefixes=" + bad).encode())
    profile = PrefixProfile.parse((raw + 'prefixes=["Trip"]').encode())
    scope = Scope(OWNER, prefixes=profile.prefixes)
    assert not scope.allows(ITEM)
    assert not scope.candidate(replace(ITEM, visibility="archive", archived=True))
    assert not Scope(OWNER, visibility=frozenset({"locked"})).candidate(
        replace(ITEM, visibility="locked")
    )

    async def run():
        lib = Fixture()
        browse = Browse(lib, None, scope)
        selection = await browse.lookup((ASSET,))
        lib.members += (Label(uuid4(), "Other"),)
        with pytest.raises(Unavailable):
            await browse.selection(selection["sheet"])
        with pytest.raises(Unavailable):
            await browse.search(Query(visibility="all"))

    asyncio.run(run())


def test_search_visibility_and_file_order():
    _, body = request(
        Query(limit=100, visibility="all", sort="desc", sort_field="size", minimum_bytes=123), None
    )
    assert body["filter"]["visibility"] == {"in": ["timeline", "archive", "hidden"]}
    assert body["filter"]["fileSizeInBytes"] == {"gte": 123}
    assert body["orderBy"]["field"] == "fileSizeInBytes"
    assert request(Query(random=True, limit=50), None)[0] == "search/random"
    for args in ({"random": True, "limit": 51}, {"visibility": "locked"}, {"sort_field": "size"}):
        with pytest.raises(Unavailable):
            Query(**args)


def test_grid_and_worker_exports():
    renderer = Renderer()
    frame = jpeg()
    grid = renderer.render([frame] * 50, sheet=True, grid=Grid(10, 120, 1))
    assert renderer.dimensions(grid) == (1200, 750)
    with pytest.raises(Unavailable):
        renderer.render([frame] * 51, sheet=True, grid=Grid())
    with pytest.raises(Unavailable):
        Grid(11, 100)

    async def run():
        processor = Processor(renderer)
        for webp in (False, True):
            data = await processor.export(frame, webp=webp, quality=91, edge=64)
            with Image.open(io.BytesIO(data)) as image:
                assert image.format == ("WEBP" if webp else "JPEG")
                assert image.size == (64, 32)
        with pytest.raises(Unavailable):
            await processor.export(frame, webp=False, quality=99, edge=64)

    asyncio.run(run())
