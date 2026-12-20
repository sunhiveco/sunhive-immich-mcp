"""Hosted-only fixture setup. The MCP package has no dependency on this script."""

import asyncio
import base64
import io
import os
import re
import secrets
import subprocess
from uuid import UUID

import httpx
from PIL import Image, ImageDraw, ImageFont
from tunnel import fixture_tunnel, pilot_session

from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.render import ContainerRenderer
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.processing import Processor
from sunhive_immich.domain.photos import Query, Unavailable
from sunhive_immich.domain.processing import EditRecipe


def fixture_url():
    if os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("The disposable integration test requires a GitHub-hosted runner")
    address = subprocess.check_output(
        ["docker", "compose", "port", "server", "2283"], text=True
    ).strip()
    if not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", address):
        raise RuntimeError("Unexpected fixture binding")
    return f"http://{address}/api/"


def create(client, route, **kwargs):
    result = client.post(route, **kwargs)
    if result.status_code not in {200, 201}:
        raise RuntimeError(f"Fixture {route} failed with HTTP {result.status_code}")
    return result.json()


def upload(client, color, visibility="timeline"):
    buffer = io.BytesIO()
    photo = Image.new("RGB", (480, 320), color)
    if color == "green":
        draw = ImageDraw.Draw(photo)
        draw.rectangle((0, 80, 480, 240), fill="white")
        draw.text(
            (240, 160), "SUNHIVE", font=ImageFont.load_default(size=74), fill="black", anchor="mm"
        )
    photo.save(buffer, format="JPEG", quality=95)
    timestamp = "2024-04-01T09:00:00.000Z"
    fields = {"fileCreatedAt": timestamp, "fileModifiedAt": timestamp, "visibility": visibility}
    image = {"assetData": (f"{color}.jpg", buffer.getvalue(), "image/jpeg")}
    return create(client, "assets", data=fields, files=image)["id"]


def roundtrip(api, files, title):
    """Work only with IDs returned as newly created during this invocation."""
    import hashlib
    from datetime import UTC, datetime

    def request(method, path, **kwargs):
        response = api.request(method, path, follow_redirects=False, **kwargs)
        print(method, path.split("/")[0], response.status_code, flush=True)
        if response.status_code not in {200, 201}:
            raise RuntimeError("Unexpected status")
        return response

    def check():
        # Immich v4 requires SHA-1 for the bulk duplicate check.
        assets = [
            {"id": name, "checksum": hashlib.sha1(data, usedforsecurity=False).hexdigest()}
            for name, data in files.items()
        ]
        rows = request("POST", "assets/bulk-upload-check", json={"assets": assets}).json()[
            "results"
        ]
        assert len(rows) == len(files) and {row["id"] for row in rows} == set(files)
        return {row["id"]: row for row in rows}

    before = check()
    created = {}
    stamp = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    for name, data in files.items():
        if before[name]["action"] != "accept":
            print("Skipping existing or rejected fixture", name)
            continue
        fields = {"fileCreatedAt": stamp, "fileModifiedAt": stamp}
        row = request(
            "POST", "assets", data=fields, files={"assetData": (name, data, "image/jpeg")}
        ).json()
        if row["status"] == "duplicate":
            print("Skipped concurrent duplicate", name)
            continue
        assert row["status"] == "created"
        created[name] = str(UUID(row["id"]))
        print("New fixture", name, len(data), flush=True)
    assert created and len(set(created.values())) == len(created)
    after = check()
    for name, aid in created.items():
        assert after[name]["reason"] == "duplicate" and after[name]["assetId"] == aid
        original = request("GET", f"assets/{aid}/original")
        assert original.content == files[name]
        print(
            "Identical original and duplicate detection verified",
            name,
            hashlib.sha256(original.content).hexdigest(),
        )
    album = request(
        "POST",
        "albums",
        json={"albumName": title + " - verification", "assetIds": list(created.values())},
    ).json()
    album_id = str(UUID(album["id"]))
    path = f"albums/{album_id}"

    def verify(expected):
        current = request("GET", path).json()
        assert current["id"] == album_id and current["albumName"] == expected
        assert current["shared"] is False and current["hasSharedLink"] is False
        assert current["assetCount"] == len(created)
        for aid in created.values():
            memberships = request("GET", "albums", params={"assetId": aid}).json()
            assert any(a["id"] == album_id for a in memberships)

    verify(title + " - verification")
    request("PATCH", path, json={"albumName": title})
    verify(title)
    print("Private album and rename verified", len(created), flush=True)
    return album_id, created


async def main():
    url = fixture_url()
    with (
        httpx.Client(base_url=url, trust_env=False, timeout=30) as owner,
        httpx.Client(base_url=url, trust_env=False, timeout=30) as reader,
    ):
        version = owner.get("server/version").json()
        assert (version["major"], version["minor"], version["patch"]) == (4, 0, 0)
        account = {"email": "owner@example.com", "password": secrets.token_hex(18)}
        create(owner, "auth/admin-sign-up", json=dict(account, name="Fixture owner"))
        session = create(owner, "auth/login", json=account)
        owner.headers["Authorization"] = "Bearer " + session["accessToken"]
        owner_id = session["userId"]
        other = {"email": "reader@example.com", "password": secrets.token_hex(18)}
        user = create(
            owner,
            "admin/users",
            json=dict(other, name="Fixture reader", notify=False, shouldChangePassword=False),
        )
        session = create(reader, "auth/login", json=other)
        reader.headers["Authorization"] = "Bearer " + session["accessToken"]
        private = upload(owner, "blue")
        shared = upload(owner, "yellow")
        mine = upload(reader, "green")
        archived = upload(reader, "red", "archive")
        create(
            owner,
            "albums",
            json={
                "albumName": "Synthetic",
                "albumUsers": [{"userId": user["id"], "role": "viewer"}],
                "assetIds": [shared],
            },
        )
        assert reader.get(f"assets/{shared}").status_code == 200
        # All four are owned by the reader, so owner filtering alone cannot pass.
        linked = upload(reader, "cyan")
        invited = upload(reader, "magenta")
        overlap = upload(reader, "orange")
        unfiled = upload(reader, "purple")
        direct = upload(reader, "pink")
        create(
            reader,
            "shared-links",
            json={"type": "INDIVIDUAL", "assetIds": [direct], "allowDownload": False},
        )
        pilot = create(
            reader,
            "albums",
            json={"albumName": "Pilot", "assetIds": [mine, linked, invited, overlap, direct]},
        )["id"]
        excluded = create(reader, "albums", json={"albumName": "Excluded", "assetIds": [overlap]})[
            "id"
        ]
        link_album = create(
            reader, "albums", json={"albumName": "Link only", "assetIds": [linked]}
        )["id"]
        create(
            reader,
            "shared-links",
            json={"type": "ALBUM", "albumId": link_album, "allowDownload": False},
        )
        create(
            reader,
            "albums",
            json={
                "albumName": "Invite",
                "albumUsers": [{"userId": owner_id, "role": "viewer"}],
                "assetIds": [invited],
            },
        )
        if os.getenv("TEST_ML") != "1":
            grants = [
                "asset.upload",
                "asset.download",
                "asset.read",
                "album.create",
                "album.update",
                "album.read",
            ]
            key = create(
                owner, "api-keys", json={"name": "Disposable transfer", "permissions": grants}
            )["secret"]
            with httpx.Client(
                base_url=url, trust_env=False, headers={"x-api-key": key}, timeout=30
            ) as test_api:
                files = {}
                for shade in ("gold", "silver"):
                    buf = io.BytesIO()
                    Image.new("RGB", (480, 320), shade).save(buf, format="JPEG")
                    files[shade + ".jpg"] = buf.getvalue()
                album_id, items = roundtrip(test_api, files, "Generated test")
                assert len(items) == 2
                assert (
                    test_api.put(
                        f"albums/{album_id}/assets", json={"ids": list(items.values())}
                    ).status_code
                    == 403
                )
                assert test_api.delete(f"albums/{album_id}").status_code == 403
        admin_secret = create(
            owner,
            "api-keys",
            json={
                "name": "restricted admin",
                "permissions": ["asset.read", "asset.view", "user.read", "album.read"],
            },
        )["secret"]
        secret = create(
            reader,
            "api-keys",
            json={
                "name": "demo",
                "permissions": ["asset.read", "asset.view", "user.read", "album.read"],
            },
        )["secret"]

    async with httpx.AsyncClient(
        base_url=url, trust_env=False, headers={"x-api-key": secret}, timeout=15
    ) as client:
        api = Immich(client)
        await api.check()
        assert await api.principal() == UUID(user["id"])
        assert await api.albums(UUID(unfiled)) == ()
        assert await api.albums(UUID(linked)) is None
        assert await api.albums(UUID(invited)) is None
        memberships = await api.albums(UUID(mine))
        assert [str(album.id) for album in memberships] == [pilot]
        await api.features()
        assert (await client.get(f"assets/{private}")).status_code in {400, 403, 404}
        assert (await client.patch(f"assets/{mine}", json={"isFavorite": True})).status_code in {
            401,
            403,
        }
        item = await api.lookup(UUID(mine))
        assert str(item.owner) == user["id"] and not item.favorite
        assert (await api.lookup(UUID(archived))).visibility == "archive"
        for _ in range(60):
            page = await api.search(Query(limit=10), None)
            ids = {str(asset.id) for asset in page.items}
            assert not {private, archived} & ids
            if {mine, linked, invited, overlap, unfiled} <= ids:
                ready = await client.get(f"assets/{mine}/thumbnail?size=thumbnail")
                if ready.status_code == 200:
                    break
            await asyncio.sleep(2)
        else:
            raise RuntimeError("Search and thumbnail did not become ready")
        first = await api.search(Query(limit=2), None)
        assert len(first.items) == 2 and first.cursor
        second = await api.search(Query(limit=2), first.cursor)
        assert len(second.items) == 2
        assert {a.id for a in first.items}.isdisjoint(a.id for a in second.items)
        data = await api.rendition(UUID(mine), preview=False)
        with Image.open(io.BytesIO(data)) as photo:
            photo.verify()

    image_id = subprocess.check_output(
        ["docker", "image", "inspect", "sunhive-m9:ci", "--format", "{{.Id}}"], text=True
    ).strip()
    async with fixture_tunnel(url, admin_secret, UUID(owner_id), admin=True):
        print("Administrator stdio opt-in and default denial passed")
    async with fixture_tunnel(url, secret, UUID(user["id"])) as (secured, profile):
        api = Immich(secured)
        await api.check()
        app = await Browse.pilot(
            api,
            ContainerRenderer(image_id),
            UUID(user["id"]),
            UUID(pilot),
            approved=frozenset(map(UUID, [mine, linked, invited, overlap])),
            excluded=frozenset([UUID(excluded)]),
        )
        # Finish model loading and indexing before launching time-bounded decoder jobs.
        if os.getenv("TEST_ML") == "1":
            features = await app.features()
            assert {"smartSearch", "ocr"} <= features, features
            for name, query in [
                ("semantic", Query(text="green sign")),
                ("ocr", Query(ocr="SUNHIVE")),
            ]:
                for attempt in range(50):
                    try:
                        matches = await app.search(query)
                    except Unavailable:
                        matches = None
                    if matches and [row["id"] for row in matches["items"]] == [mine]:
                        print(f"Generated {name} search passed")
                        break
                    if attempt % 10 == 0:
                        print(
                            f"Waiting for {name} index, request accepted {matches is not None}",
                            flush=True,
                        )
                    await asyncio.sleep(4)
                else:
                    raise RuntimeError(f"Missing {name} result")
        print("Checking isolated rendering and MCP responses", flush=True)
        filtered = await app.search(Query(albums=(UUID(pilot),), limit=10))
        assert [row["id"] for row in filtered["items"]] == [mine]
        found = await app.search(Query(limit=10))
        assert [row["id"] for row in found["items"]] == [mine]
        assert await app.count(Query()) == {"count": 1, "complete": True}
        for number in (None, 1):
            picture = await app.image(found["sheet"], number)
            with Image.open(io.BytesIO(picture)) as decoded:
                assert not decoded.getexif()
                decoded.verify()
        processor = Processor(ContainerRenderer(image_id))
        assert await processor.health()
        changed = await processor.preview(picture, EditRecipe(max_edge=160, saturation=0))
        with Image.open(io.BytesIO(changed)) as edited:
            assert max(edited.size) == 160 and not edited.getexif()
        with profile.open("a") as config:
            config.write(
                f'[photos]\nalbum="{pilot}"\napproved=["{mine}"]\nrenderer_image="{image_id}"\n'
            )
        async with pilot_session(profile, photos=True) as session:
            assert len((await session.list_tools()).tools) == 9
            page_result = await session.call_tool("search_photos", {"limit": 10})
            assert not page_result.isError
            result = page_result.structuredContent
            assert [row["id"] for row in result["items"]] == [mine]
            preview = await session.call_tool(
                "asset_preview", {"sheet": result["sheet"], "number": 1}
            )
            assert not preview.isError
            with Image.open(
                io.BytesIO(base64.b64decode(preview.content[0].data, validate=True))
            ) as image:
                image.load()
                assert not image.getexif() and image.size == (480, 320)
            blocked = await session.call_tool("search_photos", {"filters": {"reference": direct}})
            assert blocked.isError and direct not in str(blocked) and secret not in str(blocked)
        for forbidden in [direct, archived, shared, linked, invited, overlap, unfiled]:
            try:
                await app.search(Query(reference=UUID(forbidden)))
            except Unavailable:
                continue
            raise AssertionError("restricted reference accepted")
        print("Immich v4 scoped metadata, image and denial checks passed")


if __name__ == "__main__":
    asyncio.run(main())
