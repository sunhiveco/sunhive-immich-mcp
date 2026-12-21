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


# No arbitrary routes, API keys, administration or permanent deletion endpoints.
_WRITE_ROUTES = {
    "GET": re.compile(
        rf"/api/(?:queues|timeline/buckets|server/config|memories|duplicates|stacks|faces|people/{_ID}/(?:thumbnail|statistics)|assets/{_ID}/(?:metadata|ocr)|assets/{_ID}/original|(?:albums|people|tags|shared-links)(?:/{_ID})?|stacks/{_ID})"
    ),
    "POST": re.compile(
        r"/api/(?:search/statistics|albums|assets|assets/bulk-upload-check|assets/jobs|trash/restore/assets|people/merge|tags|stacks|shared-links)"
    ),
    "PATCH": re.compile(rf"/api/(?:assets|(?:assets|albums|people|tags|stacks)/{_ID})"),
    "PUT": re.compile(
        rf"/api/(?:tags|tags/assets|people/{_ID}/reassign|(?:albums|tags)/{_ID}/assets)"
    ),
    "DELETE": re.compile(
        rf"/api/(?:assets|tags/assets|(?:albums|tags)/{_ID}(?:/assets)?|shared-links/{_ID}|stacks/{_ID}(?:/assets/{_ID})?)"
    ),
}
_QUERIES = {
    "/api/timeline/buckets": {
        "userId",
        "visibility",
        "withPartners",
        "withStacked",
        "isTrashed",
        "personId",
        "albumId",
        "tagId",
        "isFavorite",
    },
    "/api/faces": {"id"},
    "/api/memories": {"for", "page", "size", "isTrashed"},
    "/api/albums": {"assetId", "id", "isOwned", "isShared"},
    "/api/people": {"name", "page", "size", "withHidden", "isHidden", "isFavorite"},
    "/api/shared-links": {"id"},
}


def _writer_route(request: httpx.Request) -> bool:
    route = request.url.raw_path.partition(b"?")[0].decode("ascii")
    pattern = _WRITE_ROUTES.get(request.method)
    if pattern is None or not pattern.fullmatch(route):
        return False
    if request.url.query:
        params = request.url.params
        if (
            request.method != "GET"
            or len(params.multi_items()) != len(params.keys())
            or not set(params.keys()) <= _QUERIES.get(route, set())
        ):
            return False
    if request.method == "DELETE" and route == "/api/assets":
        import json

        try:
            payload = json.loads(request.content)
            return (
                isinstance(payload, dict)
                and set(payload) == {"force", "ids"}
                and payload["force"] is False
                and isinstance(payload["ids"], list)
                and 1 <= len(payload["ids"]) <= 25
                and all(isinstance(i, str) and re.fullmatch(_ID, i) for i in payload["ids"])
            )
        except (ValueError, httpx.RequestNotRead):
            return False
    return True


def _allowed(request: httpx.Request, endpoint: httpx.URL, *, writer: bool = False) -> bool:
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
    if writer and _writer_route(request):
        return True
    route = url.raw_path.decode("ascii")
    if request.method == "GET":
        return _READ.fullmatch(route) is not None
    return request.method == "POST" and _SEARCH.fullmatch(route) is not None


class _BoundTransport(httpx.AsyncBaseTransport):
    def __init__(
        self,
        endpoint: httpx.URL,
        token: str,
        context: ssl.SSLContext,
        identity_only: bool,
        writer: bool = False,
    ):
        self._writer = writer
        self._identity_only = identity_only
        self._endpoint = endpoint
        self._token = token
        self._inner = httpx.AsyncHTTPTransport(verify=context, trust_env=False, retries=0)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not _allowed(request, self._endpoint, writer=self._writer):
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
    port: int, ca_file: Path, token: str, *, identity_only: bool = True, writer: bool = False
) -> httpx.AsyncClient:
    """Trust only the explicit CA. Do not inherit proxies, custom trust roots or TLS key logs."""
    if type(port) is not int or not 1024 <= port <= 65535 or not token or not ca_file.is_absolute():
        raise Unavailable
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cafile=str(ca_file))
    origin = httpx.URL(f"https://127.0.0.1:{port}/")
    return _client(origin, token, context, identity_only, writer)


def validate_host(host: str) -> None:
    labels = host.split(".")
    if (
        len(host) > 253
        or len(labels) < 2
        or labels[-1].isdigit()
        or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels)
    ):
        raise Unavailable


def https_client(
    host: str, token: str, *, identity_only: bool = True, writer: bool = False
) -> httpx.AsyncClient:
    """Accept only a configured DNS hostname on the standard HTTPS port."""
    validate_host(host)
    if not token:
        raise Unavailable
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_default_certs()
    return _client(httpx.URL(f"https://{host}/"), token, context, identity_only, writer)


def _client(
    origin: httpx.URL,
    token: str,
    context: ssl.SSLContext,
    identity_only: bool,
    writer: bool = False,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=origin.join("api/"),
        transport=_BoundTransport(origin, token, context, identity_only, writer),
        trust_env=False,
        follow_redirects=False,
        timeout=6,
    )
