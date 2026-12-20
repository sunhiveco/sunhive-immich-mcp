"""TLS-only transport for a fixed HTTPS origin or an authenticated loopback tunnel."""

import re
import ssl
from pathlib import Path

import httpx

from sunhive_immich.domain.photos import Unavailable

_ID = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"
_READ = re.compile(
    rf"/api/(?:server/(?:version|features)|api-keys/me|users/me|assets/{_ID}"
    rf"|assets/{_ID}/thumbnail\?size=(?:thumbnail|preview)"
    rf"|albums\?(?:assetId={_ID}|id={_ID}&isOwned=true&isShared=false))"
)
_IDENTITY = {b"/api/server/version", b"/api/api-keys/me", b"/api/users/me"}
_SEARCH = re.compile(r"/api/search/(?:metadata|smart|random)")


def _allowed(request: httpx.Request, endpoint: httpx.URL) -> bool:
    url = request.url
    if (
        url.copy_with(path="/", query=None) != endpoint
        or url.userinfo
        or url.fragment
        or request.headers.get_list("host") != [endpoint.netloc.decode("ascii")]
        or any(
            k in request.headers
            for k in ("authorization", "cookie", "x-api-key", "proxy-authorization")
        )
        or "sni_hostname" in request.extensions
    ):
        return False
    route = url.raw_path.decode("ascii")
    if request.method == "GET":
        return _READ.fullmatch(route) is not None
    return request.method == "POST" and _SEARCH.fullmatch(route) is not None


class _BoundTransport(httpx.AsyncBaseTransport):
    def __init__(
        self, endpoint: httpx.URL, token: str, context: ssl.SSLContext, identity_only: bool
    ):
        self._identity_only = identity_only
        self._endpoint = endpoint
        self._token = token
        self._inner = httpx.AsyncHTTPTransport(verify=context, trust_env=False, retries=0)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not _allowed(request, self._endpoint):
            raise Unavailable
        if self._identity_only and request.url.raw_path not in _IDENTITY:
            raise Unavailable
        if request.url.raw_path == b"/api/server/version":
            return await self._inner.handle_async_request(request)
        request.headers["x-api-key"] = self._token
        try:
            return await self._inner.handle_async_request(request)
        finally:
            del request.headers["x-api-key"]

    async def aclose(self) -> None:
        await self._inner.aclose()


def restricted_client(
    port: int, ca_file: Path, token: str, *, identity_only: bool = True
) -> httpx.AsyncClient:
    """Trust only the explicit CA. Do not inherit proxies, custom trust roots or TLS key logs."""
    if type(port) is not int or not 1024 <= port <= 65535 or not token or not ca_file.is_absolute():
        raise Unavailable
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cafile=str(ca_file))
    origin = httpx.URL(f"https://127.0.0.1:{port}/")
    return _client(origin, token, context, identity_only)


def validate_host(host: str) -> None:
    labels = host.split(".")
    if (
        len(host) > 253
        or len(labels) < 2
        or labels[-1].isdigit()
        or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels)
    ):
        raise Unavailable


def https_client(host: str, token: str, *, identity_only: bool = True) -> httpx.AsyncClient:
    """Accept only a configured DNS hostname on the standard HTTPS port."""
    validate_host(host)
    if not token:
        raise Unavailable
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_default_certs()
    return _client(httpx.URL(f"https://{host}/"), token, context, identity_only)


def _client(
    origin: httpx.URL, token: str, context: ssl.SSLContext, identity_only: bool
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=origin.join("api/"),
        transport=_BoundTransport(origin, token, context, identity_only),
        trust_env=False,
        follow_redirects=False,
        timeout=6,
    )
