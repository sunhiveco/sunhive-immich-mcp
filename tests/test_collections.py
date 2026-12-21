import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from sunhive_immich.adapters.catalog_tools import register_catalog
from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.adapters.v4.collections import Collections
from sunhive_immich.domain.access import Access
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.writes import Intent

OWNER = uuid4()
ALBUM = uuid4()
ONE, TWO = uuid4(), uuid4()
NOW = "2026-01-01T12:00:00Z"


def asset(uid):
    return dict(
        id=str(uid),
        ownerId=str(OWNER),
        type="IMAGE",
        visibility="timeline",
        updatedAt=NOW,
        isTrashed=False,
        isOffline=False,
        isArchived=False,
        checksum="fixture",
        originalFileName="IMG_100.jpg",
        fileCreatedAt=NOW,
        exifInfo={"model": "Demo"},
    )


def album():
    return dict(
        id=str(ALBUM),
        albumName="Trip",
        assetCount=1,
        description=None,
        updatedAt=NOW,
        shared=False,
        hasSharedLink=False,
        albumThumbnailAssetId=None,
        albumUsers=[{"role": "owner", "user": {"id": str(OWNER)}}],
    )


@asynccontextmanager
async def directory(handle, grants=(), admin=False):
    identity = Access(OWNER, admin, frozenset(), frozenset(), (uuid4(), frozenset(grants), "1"))

    async def access():
        return identity

    async with httpx.AsyncClient(
        base_url="https://demo.invalid/", transport=httpx.MockTransport(handle)
    ) as client:
        yield Collections(Api(client, OWNER, access, identity, allow_admin=admin))


def test_private_directory_and_admin_opt_in():
    async def scenario():
        person = {
            "id": str(ONE),
            "name": "Test",
            "isHidden": False,
            "sharedBy": [],
            "sharedWith": [],
            "thumbnailPath": "private",
        }

        def handle(req):
            if req.url.path == "/albums":
                return httpx.Response(200, json=[album(), {**album(), "hasSharedLink": True}])
            if req.url.path == "/people":
                return httpx.Response(
                    200,
                    json={
                        "people": [
                            person,
                            {**person, "isHidden": True},
                            {**person, "sharedBy": [{}]},
                        ]
                    },
                )
            if req.url.path == "/tags":
                return httpx.Response(
                    200, json=[{"id": str(ONE), "name": "Child", "value": "Parent/Child"}]
                )
            if req.url.path == "/queues":
                return httpx.Response(
                    200,
                    json=[
                        dict(
                            name="ocr",
                            isPaused=True,
                            statistics=dict(
                                active=1, completed=2, delayed=0, failed=1, waiting=4, paused=4
                            ),
                            jobs=["private"],
                        )
                    ],
                )
            return httpx.Response(200, json=person)

        scopes = {"album.read", "person.read", "tag.read", "queue.read"}
        async with directory(handle, scopes) as reader:
            app = FastMCP()
            register_catalog(app, reader)
            assert "processing_status" not in {t.name for t in await app.list_tools()}
            with pytest.raises(Unavailable):
                await reader.queues()
            assert len((await reader.catalog("albums")).items) == 1
            people = await reader.catalog("people")
            assert len(people.items) == 1 and "private" not in repr(people)
            assert (await reader.catalog("tags", name="Parent")).items[0].id == ONE
            with pytest.raises(Unavailable):
                await reader.catalog("people", uid=TWO)
        async with directory(handle, scopes, True) as reader:
            result = await reader.queues()
            assert result[0].waiting == 4 and "private" not in repr(result)
        async with directory(handle, (), True) as reader:
            with pytest.raises(Unavailable):
                await reader.queues()

    asyncio.run(scenario())


def test_album_lifecycle_and_readback():
    async def scenario():
        current = None
        ids = []

        def handle(req):
            nonlocal current
            path = req.url.path
            data = json.loads(req.content) if req.content else {}
            if path.startswith("/assets/"):
                return httpx.Response(200, json=asset(UUID(path.split("/")[-1])))
            if path == "/search/metadata":
                assert data["filter"]["albumIds"]["all"] == [str(ALBUM)]
                return httpx.Response(
                    200, json={"assets": {"items": [asset(uid) for uid in ids], "nextCursor": None}}
                )
            if path == "/albums":
                if req.method == "POST":
                    ids.extend(data["assetIds"])
                    current = {**album(), "albumName": data["albumName"], "assetCount": len(ids)}
                    return httpx.Response(201, json=current)
                return httpx.Response(200, json=[current] if current else [])
            if path == f"/albums/{ALBUM}/assets":
                for uid in data["ids"]:
                    if req.method == "PUT":
                        ids.append(uid)
                    else:
                        ids.remove(uid)
                current["assetCount"] = len(ids)
                return httpx.Response(200, json=[{"id": i, "success": True} for i in data["ids"]])
            assert path == f"/albums/{ALBUM}"
            if req.method == "DELETE":
                current = None
                return httpx.Response(204)
            if req.method == "PATCH":
                current.update(data)
            return httpx.Response(200, json=current)

        async with directory(handle) as writer:

            async def change(action, **args):
                intent = Intent(action, **args)
                await writer.inspect(intent)
                return await writer.apply(intent)

            event = json.dumps(
                {
                    "name": "Trip",
                    "start": "2026-01-01T11:00:00Z",
                    "end": "2026-01-01T13:00:00Z",
                    "camera": "Demo",
                }
            )
            with pytest.raises(Refused):
                await change("event_file", ids=(ONE,), value=event.replace("Demo", "Different"))
            result = await change("event_file", ids=(ONE,), value=event)
            assert result["by_camera"] == {"Demo": 1}
            with pytest.raises(Refused):
                await change("album_create", ids=(TWO,), value="TRIP")
            await change("album_rename", target=ALBUM, value="Renamed")
            await change("album_cover", target=ALBUM, related=ONE)
            await change("album_description", target=ALBUM, value="Caption")
            await change("album_sort", target=ALBUM, value="desc")
            assert (await change("album_add", target=ALBUM, ids=(TWO,)))["count"] == 2
            assert (await change("album_remove", target=ALBUM, ids=(TWO,)))["count"] == 1
            current["assetCount"] = 3
            with pytest.raises(Refused):
                await change("album_delete", target=ALBUM)
            current["assetCount"] = 1
            assert (await change("album_delete", target=ALBUM))["preserved"] == 1

    asyncio.run(scenario())


def test_only_this_session_can_revoke_an_unchanged_share():
    async def scenario():
        link = None

        def handle(req):
            nonlocal link
            if req.url.path == f"/assets/{ONE}":
                return httpx.Response(200, json=asset(ONE))
            if req.method == "POST":
                data = json.loads(req.content)
                assert (
                    not data["allowDownload"]
                    and not data["showMetadata"]
                    and not data["allowUpload"]
                )
                link = {
                    **data,
                    "key": "SYNTHETIC_LINK_123",
                    "userId": str(OWNER),
                    "id": str(TWO),
                    "assets": [asset(ONE)],
                }
            if req.method == "DELETE":
                link = None
                return httpx.Response(204)
            return httpx.Response(200, json=link or [])

        expiry = (datetime.now(UTC) + timedelta(hours=1)).replace(microsecond=0).isoformat()
        create = Intent("share_create", ids=(ONE,), value=expiry)
        revoke = Intent("share_revoke", target=TWO)
        async with directory(handle) as writer:
            with pytest.raises(Refused):
                await writer.inspect(
                    Intent("share_create", ids=(ONE,), value="2020-01-01T00:00:00Z")
                )
            await writer.inspect(create)
            assert (await writer.apply(create))["share_path"] == "/share/SYNTHETIC_LINK_123"
            async with directory(handle) as other:
                with pytest.raises(Refused):
                    await other.inspect(revoke)
            link["assets"] = [asset(uuid4())]
            with pytest.raises(Refused):
                await writer.inspect(revoke)
            link["assets"] = [asset(ONE)]
            await writer.inspect(revoke)
            assert (await writer.apply(revoke))["revoked"]
            with pytest.raises(Refused):
                await writer.apply(revoke)

    asyncio.run(scenario())
