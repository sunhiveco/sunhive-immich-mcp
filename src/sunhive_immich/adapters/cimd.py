"""Read public OAuth client metadata with bounded, pinned HTTPS."""

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping
from time import monotonic
from urllib.parse import urlsplit

from sunhive_immich.adapters.public_https import fetch_public_https
from sunhive_immich.adapters.restricted import validate_host
from sunhive_immich.domain.oauth import https_url, redirect_url
from sunhive_immich.domain.photos import Unavailable

_LIMIT = 16_384
_TIMEOUT = 4
_CACHE_SECONDS = 300


def cimd_url(value: str) -> bool:
    if not https_url(value):
        return False
    url = urlsplit(value)
    hostname = url.hostname
    if not hostname or url.netloc != hostname or url.path in ("", "/") or "?" in value:
        return False
    try:
        validate_host(hostname)
    except Unavailable:
        return False
    return True


async def read_document(value: str) -> bytes:
    host = urlsplit(value).hostname
    if host is None or not cimd_url(value):
        raise Unavailable
    raw, _ = await fetch_public_https(
        host, value, frozenset({"application/json"}), _LIMIT, timeout=_TIMEOUT
    )
    return raw


def _supports_public_client(data: dict[str, object]) -> bool:
    # During the CIMD transition the array advertises usable methods. The
    # legacy singular field can still name the client's preferred method.
    if "token_endpoint_auth_methods_supported" not in data:
        return data.get("token_endpoint_auth_method") == "none"
    offered = data["token_endpoint_auth_methods_supported"]
    return (
        isinstance(offered, list)
        and 1 <= len(offered) <= 16
        and all(isinstance(method, str) for method in offered)
        and "none" in offered
    )


class ClientDirectory:
    def __init__(
        self,
        documents: frozenset[str],
        preregistered: Mapping[str, frozenset[str]],
        fetch: Callable[[str], Awaitable[bytes]] = read_document,
    ) -> None:
        if any(not cimd_url(url) for url in documents) or any(
            not client
            or not client.isascii()
            or not client.isprintable()
            or len(client) > 512
            or any(char.isspace() for char in client)
            or "://" in client
            or not redirects
            or any(not redirect_url(uri) for uri in redirects)
            for client, redirects in preregistered.items()
        ):
            raise ValueError("Invalid OAuth client registration.")
        self._documents = documents
        self._registered = dict(preregistered)
        self._fetch = fetch
        self._cache: dict[str, tuple[float, frozenset[str]]] = {}
        self._locks = {url: asyncio.Lock() for url in documents}

    def known(self, client: str) -> bool:
        return client in self._documents or client in self._registered

    async def redirects(self, client: str) -> frozenset[str]:
        if client not in self._documents:
            return self._registered.get(client, frozenset())
        async with self._locks[client]:
            deadline, cached = self._cache.get(client, (0, frozenset()))
            if deadline > monotonic():
                return cached
            try:
                payload = await self._fetch(client)
                if len(payload) > _LIMIT:
                    raise ValueError
                data = json.loads(payload)
                redirects = data.get("redirect_uris") if isinstance(data, dict) else None
                if (
                    not isinstance(data, dict)
                    or data.get("client_id") != client
                    or not _supports_public_client(data)
                    or not isinstance(redirects, list)
                    or not 1 <= len(redirects) <= 16
                    or not all(isinstance(uri, str) and redirect_url(uri) for uri in redirects)
                ):
                    raise ValueError
                cached = frozenset(redirects)
            except (OSError, ValueError, RecursionError, Unavailable):
                cached = frozenset()
            self._cache[client] = (monotonic() + (_CACHE_SECONDS if cached else 10), cached)
            return cached
