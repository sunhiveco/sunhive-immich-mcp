"""Generated geometric scenes and partial v4 wire fixtures. No network or file input."""

import io
import json
from datetime import datetime
from typing import Any
from uuid import UUID

import httpx
from PIL import Image, ImageDraw

OWNER = UUID(int=1, version=4)
SCENES = (
    "sunset beach",
    "mountain lake",
    "sunset mountains",
    "city night",
    "beach noon",
    "lake noon",
    "city sunset",
    "mountain snow",
    "beach night",
    "lake sunset",
)


def _id(number: int) -> str:
    return str(UUID(int=number, version=4))


def _albums(i: int) -> list[dict[str, object]]:
    albums: list[dict[str, object]] = []
    for offset, name in enumerate(("Coast", "Peaks")):
        if i % 3 == offset + 1 or i == 8:
            albums.append(
                dict(id=_id(200 + offset), albumName=name, shared=False, hasSharedLink=False)
            )
    return albums


def fixture(i: int) -> dict[str, Any]:
    name = f"scene-{i + 1:02}.jpg"
    people = [
        dict(id=_id(300 + offset), name=person, isHidden=False, sharedBy=[])
        for offset, person in enumerate(("Alex", "Robin"))
        if i % (offset + 2) == 0
    ]
    tags = [dict(id=_id(401), name="Travel")]
    if "sunset" in SCENES[i]:
        tags.append(dict(id=_id(400), name="Sunset"))
    exif = dict(
        city="Amber Bay" if i % 2 == 0 else "Silver Hill",
        state="North" if i % 2 == 0 else "South",
        country="Exampleland",
        make="Demo",
        model="Alpha" if i % 2 == 0 else "Beta",
        lensModel="Prime",
        fileSizeInByte=(i + 1) * 1024,
        rating=5 if i % 2 == 0 else 3,
        description=SCENES[i],
    )
    return dict(
        id=_id(i + 100),
        albums=_albums(i),
        people=people,
        tags=tags,
        exifInfo=exif,
        originalFileName=name,
        originalPath=f"/synthetic/scenes/{name}",
        libraryId=_id(700),
        duplicateId=_id(500) if i in (0, 2) else None,
        stack={"id": _id(600)} if i in (3, 6) else None,
        width=960,
        height=640,
        ownerId=str(OWNER),
        fileCreatedAt=f"2026-01-{i + 1:02}T12:00:00Z",
        type="IMAGE",
        visibility="timeline",
        isArchived=False,
        isTrashed=False,
        isOffline=False,
        isFavorite=i % 2 == 0,
    )


def scene(index: int, preview: bool) -> bytes:
    name = SCENES[index]
    w = 960 if preview else 288
    h = w * 2 // 3
    sky = "#fa996d" if "sunset" in name else "#183557" if "night" in name else "#80cfe4"
    image = Image.new("RGB", (w, h), sky)
    d = ImageDraw.Draw(image)
    x = w * (index % 5 + 1) // 6
    d.ellipse((x - w // 14, h // 4, x + w // 14, h // 4 + w // 7), fill="#fff1ba")
    d.rectangle((0, h * 2 // 3, w, h), fill="#226787")
    if "mountain" in name:
        d.polygon(
            [
                (0, h * 2 // 3),
                (w // 3, h // 5),
                (w // 2, h // 2),
                (w * 2 // 3, h // 3),
                (w, h * 2 // 3),
            ],
            fill="#254759",
        )
    if "city" in name:
        for j in range(12):
            d.rectangle(
                (j * w // 12, h // 3 + (j * 19) % (h // 4), (j + 1) * w // 12 - 2, h * 2 // 3),
                fill="#213543",
            )
    if "beach" in name:
        d.polygon([(0, h * 3 // 4), (w, h * 9 // 10), (w, h), (0, h)], fill="#f6d690")
    out = io.BytesIO()
    image.save(out, format="JPEG")
    return out.getvalue()


def _matches(i: int, row: dict[str, Any], filters: dict[str, Any]) -> bool:
    for key, rule in filters.items():
        if key in {"albumIds", "tagIds", "personIds"}:
            items = {"albumIds": row["albums"], "tagIds": row["tags"], "personIds": row["people"]}[
                key
            ]
            if not set(rule["all"]).issubset(item["id"] for item in items):
                return False
        elif key == "takenAt":
            taken = datetime.fromisoformat(row["fileCreatedAt"])
            if "gte" in rule and taken < datetime.fromisoformat(rule["gte"]):
                return False
            if "lt" in rule and taken >= datetime.fromisoformat(rule["lt"]):
                return False
        elif key == "ocr":
            recognized = "ticket" if i % 4 == 0 else ""
            if rule["matches"].casefold() not in recognized:
                return False
        else:
            value: object
            if key == "hasAlbums":
                value = bool(row["albums"])
            elif key == "visibility":
                # The index can lag behind a visibility change. Return the current
                # row for the policy to reject even if the index still lists it.
                value = "timeline"
            elif key in {
                "city",
                "country",
                "state",
                "make",
                "model",
                "lensModel",
                "rating",
                "description",
            }:
                value = row["exifInfo"][key]
            elif key in {"id", "type", "isOffline", "isFavorite", "originalFileName", "libraryId"}:
                value = row[key]
            else:
                raise ValueError("Unsupported fixture filter")
            if value != rule["eq"]:
                return False
    return True


class Demo:
    def __init__(self) -> None:
        self.rows = [fixture(i) for i in range(len(SCENES))]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/api/server/version":
            return httpx.Response(200, json={"major": 4, "minor": 0, "patch": 0})
        if request.method == "GET":
            if path == "/api/server/features":
                return httpx.Response(
                    200, json=dict(smartSearch=True, facialRecognition=True, ocr=True, search=True)
                )
            if path == "/api/users/me":
                return httpx.Response(200, json={"id": str(OWNER), "isAdmin": False})
            if path == "/api/api-keys/me":
                return httpx.Response(
                    200,
                    json={
                        "id": _id(2),
                        "name": "demo",
                        "createdAt": "2026-01-01T00:00:00Z",
                        "updatedAt": "2026-01-01T00:00:00Z",
                        "permissions": ["asset.read", "asset.view", "user.read", "album.read"],
                    },
                )
            if path == "/api/albums":
                asset = request.url.params.get("assetId")
                albums = {
                    album["id"]: album
                    for row in self.rows
                    if asset is None or row["id"] == asset
                    for album in row["albums"]
                    if request.url.params.get("id") in (None, album["id"])
                }
                return httpx.Response(200, json=list(albums.values()))
        if request.method == "POST" and path in {
            "/api/search/metadata",
            "/api/search/smart",
            "/api/search/random",
        }:
            try:
                body = json.loads(request.content)
                filters = body.get("filter", {})
                words = body.get("query", "").lower().split()
                reference = body.get("queryAssetId")
                similar: set[str] = set()
                if reference:
                    for i, row in enumerate(self.rows):
                        if row["id"] == reference:
                            similar = set(SCENES[i].split())
                            break
                    else:
                        return httpx.Response(404)
                matches = [
                    row
                    for i, row in enumerate(self.rows)
                    if all(word in SCENES[i] for word in words)
                    and (
                        not reference
                        or (reference != row["id"] and similar.intersection(SCENES[i].split()))
                    )
                    and _matches(i, row, filters)
                ]
                order = body.get("orderBy", {})
                if order.get("field") == "fileCreatedAt":
                    matches.sort(
                        key=lambda a: a["fileCreatedAt"],
                        reverse=order["direction"].lower() == "desc",
                    )
                start = int(body.get("cursor", "0"))
                end = start + body.get("size", 10)
                if path == "/api/search/random":
                    # Deterministic permutation makes random discovery reproducible.
                    matches = matches[1::2] + matches[::2]
                    return httpx.Response(200, json=matches[start:end])
                page = matches[start:end]
            except (KeyError, TypeError, ValueError, AttributeError):
                return httpx.Response(400)
            return httpx.Response(
                200,
                json={
                    "assets": {
                        "items": page,
                        "count": len(page),
                        "nextCursor": str(end) if end < len(matches) else None,
                        "nextPage": None,
                    }
                },
            )
        if request.method == "GET":
            for i, row in enumerate(self.rows):
                base = f"/api/assets/{row['id']}"
                if path == base:
                    return httpx.Response(200, json=row)
                size = request.url.params.get("size")
                if path == base + "/thumbnail" and size in {"thumbnail", "preview"}:
                    return httpx.Response(
                        200,
                        content=scene(i, size == "preview"),
                        headers={"Content-Type": "image/jpeg"},
                    )
        return httpx.Response(404)
