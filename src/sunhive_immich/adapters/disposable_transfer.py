"""A disposable v4 fixture probe. No user-selected bytes, filenames or asset IDs."""

import hashlib
import io
import json
import re
from typing import Any
from uuid import UUID

import httpx
from PIL import Image

from sunhive_immich.domain.photos import Unavailable

_LIMIT = 64 * 1024


def _read(
    client: httpx.Client, method: str, route: str, *, original: bool = False, **kwargs: Any
) -> bytes:
    if client.trust_env or not re.fullmatch(
        r"http://127\.0\.0\.1:[1-9][0-9]{0,4}/api/", str(client.base_url)
    ):
        raise Unavailable
    with client.stream(
        method,
        route,
        headers={"Accept-Encoding": "identity"},
        follow_redirects=False,
        timeout=15,
        **kwargs,
    ) as response:
        media = response.headers.get("content-type", "").split(";")[0]
        size = response.headers.get("content-length")
        if (
            response.status_code not in ({200, 201} if method == "POST" else {200})
            or media != ("image/jpeg" if original else "application/json")
            or response.headers.get("content-encoding", "identity") != "identity"
            or (size is not None and not 0 < int(size) <= _LIMIT)
        ):
            raise Unavailable
        buf = bytearray()
        for chunk in response.iter_bytes(chunk_size=8192):
            if len(buf) + len(chunk) > _LIMIT:
                raise Unavailable
            buf.extend(chunk)
        if size is not None and int(size) != len(buf):
            raise Unavailable
        return bytes(buf)


def _row(client: httpx.Client, method: str, route: str, **kwargs: Any) -> dict[str, Any]:
    value = json.loads(_read(client, method, route, **kwargs))
    if not isinstance(value, dict):
        raise Unavailable
    return value


def _generated() -> dict[str, bytes]:
    files = {}
    for shade in ("gold", "silver"):
        buf = io.BytesIO()
        Image.new("RGB", (480, 320), shade).save(buf, format="JPEG")
        files[shade + ".jpg"] = buf.getvalue()
    return files


def _check(client: httpx.Client, files: dict[str, bytes]) -> dict[str, dict[str, Any]]:
    # Immich's bulk endpoint requires SHA-1. Original verification uses SHA-256.
    assets = [
        {"id": name, "checksum": hashlib.sha1(data, usedforsecurity=False).hexdigest()}
        for name, data in files.items()
    ]
    results = _row(client, "POST", "assets/bulk-upload-check", json={"assets": assets})["results"]
    if not isinstance(results, list) or len(results) != len(files):
        raise Unavailable
    rows = {r["id"]: r for r in results if isinstance(r, dict)}
    if set(rows) != set(files):
        raise Unavailable
    return rows


def _transfer(client: httpx.Client, owner: UUID) -> dict[str, str]:
    if not owner.int or _row(client, "GET", "users/me")["id"] != str(owner):
        raise Unavailable
    files = _generated()
    if any(not 0 < len(data) <= _LIMIT for data in files.values()):
        raise Unavailable
    if any(
        row["action"] != "accept" or row.get("assetId") is not None
        for row in _check(client, files).values()
    ):
        raise Unavailable
    created: dict[str, str] = {}
    stamp = "2024-04-01T09:00:00.000Z"
    for name, data in files.items():
        row = _row(
            client,
            "POST",
            "assets",
            data={"fileCreatedAt": stamp, "fileModifiedAt": stamp},
            files={"assetData": (name, data, "image/jpeg")},
        )
        if row["status"] != "created" or not isinstance(row["id"], str):
            raise Unavailable
        uid = UUID(row["id"])
        if not uid.int or str(uid) in created.values():
            raise Unavailable
        created[name] = str(uid)
    after = _check(client, files)
    for name, aid in created.items():
        duplicate = after[name]
        if (
            duplicate["action"] != "reject"
            or duplicate["reason"] != "duplicate"
            or duplicate["assetId"] != aid
        ):
            raise Unavailable
        asset = _row(client, "GET", f"assets/{aid}")
        if (
            asset["id"] != aid
            or asset["ownerId"] != str(owner)
            or asset["originalFileName"] != name
            or asset["type"] != "IMAGE"
            or asset["visibility"] != "timeline"
            or asset["isArchived"] is not False
            or asset["isTrashed"] is not False
            or asset["isOffline"] is not False
        ):
            raise Unavailable
        original = _read(client, "GET", f"assets/{aid}/original", original=True)
        if (
            len(original) != len(files[name])
            or hashlib.sha256(original).digest() != hashlib.sha256(files[name]).digest()
        ):
            raise Unavailable
    return created


def generated_roundtrip(client: httpx.Client, owner: UUID) -> dict[str, str]:
    """Fail closed on preexisting images, concurrent duplicates or unverified results."""
    try:
        return _transfer(client, owner)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, RecursionError):
        raise Unavailable from None
