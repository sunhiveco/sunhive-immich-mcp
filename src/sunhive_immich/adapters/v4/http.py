"""Bounded response reader shared by the v4 clients. Origin policy lives in the transport."""

import asyncio
from typing import Any

import httpx

from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import ORIGINAL_BYTES

JSON = frozenset({"application/json"})
IMAGES = frozenset({"image/jpeg", "image/png", "image/webp"})


async def response_bytes(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    *,
    limit: int,
    types: frozenset[str],
    statuses: tuple[int, ...] = (200,),
    **options: Any,
) -> bytes:
    if not 0 < limit <= ORIGINAL_BYTES:
        raise Unavailable
    try:
        async with (
            asyncio.timeout(30 if limit > 4_000_000 else 10),
            client.stream(
                method,
                path,
                follow_redirects=False,
                headers={"Accept-Encoding": "identity"},
                timeout=10,
                **options,
            ) as response,
        ):
            if response.status_code not in statuses:
                raise Unavailable
            if response.status_code == 204:
                return b""
            if (
                response.headers.get("content-type", "").split(";")[0].strip().lower() not in types
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise Unavailable
            size = response.headers.get("content-length")
            if size is not None and not 0 <= int(size) <= limit:
                raise Unavailable
            data = bytearray()
            async for block in response.aiter_bytes(chunk_size=65536):
                if len(data) + len(block) > limit:
                    raise Unavailable
                data.extend(block)
            if size is not None and len(data) != int(size):
                raise Unavailable
            return bytes(data)
    except (httpx.HTTPError, TimeoutError, ValueError):
        raise Unavailable from None
