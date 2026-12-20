"""Generated geometric scenes and partial v4 wire fixtures. No network or file input."""

import io
import json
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


def fixture(i: int) -> dict[str, object]:
    return dict(
        id=str(UUID(int=i + 100, version=4)),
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


class Demo:
    def __init__(self) -> None:
        self.rows = [fixture(i) for i in range(len(SCENES))]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/api/server/version":
            return httpx.Response(200, json={"major": 4, "minor": 0, "patch": 0})
        if request.method == "POST" and path in {"/api/search/metadata", "/api/search/smart"}:
            body = json.loads(request.content)
            filters = body["filter"]
            words = body.get("query", "").lower().split()
            matches = [
                row
                for i, row in enumerate(self.rows)
                if all(word in SCENES[i] for word in words)
                and ("isFavorite" not in filters or row["isFavorite"])
                and ("hasAlbums" not in filters or i % 3 == 0)
            ]
            start = int(body.get("cursor", "0"))
            end = start + body["size"]
            page = matches[start:end]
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
