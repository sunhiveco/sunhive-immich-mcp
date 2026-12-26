"""OAuth resource discovery, token verification and linked remote session dispatch."""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from time import time
from urllib.parse import quote_plus, urlsplit

import httpx
from starlette.datastructures import Headers
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

_SCOPE = re.compile(r"[a-zA-Z0-9_.:-]{1,128}")
_BEARER = re.compile(r"Bearer ([A-Za-z0-9._~+/-]+=*)", re.IGNORECASE)
_MAX_AUTHORIZATION = 16_384
_VERIFY_TIMEOUT = 5
_MAX_INTROSPECTION_BYTES = 32_768


@dataclass(frozen=True, slots=True)
class VerifiedAccess:
    """Identity returned only after token validity checks by a trusted verifier."""

    issuer: str
    subject: str
    client_id: str
    resource: str
    scopes: frozenset[str]


class VerificationUnavailable(Exception):
    """Verification could not complete, for example after an issuer outage."""


VerifyAccess = Callable[[str], Awaitable[VerifiedAccess | None]]
DispatchAccess = Callable[[VerifiedAccess, Scope, Receive, Send], Awaitable[None]]
_request_access: ContextVar[Callable[[frozenset[str]], Awaitable[None]] | None] = ContextVar(
    "remote_request_access", default=None
)


async def recheck_request_access(required_scopes: frozenset[str] = frozenset()) -> None:
    """Require the same grant inside a long-running request, without handing out its bearer."""
    recheck = _request_access.get()
    if recheck is None:
        raise VerificationUnavailable
    await recheck(required_scopes)


def _https_parts(value: str) -> tuple[str, str]:
    parsed = urlsplit(value)
    if (
        not value.isascii()
        or any(char.isspace() for char in value)
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
        or parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or "?" in value
        or "#" in value
        or "\\" in value
        or '"' in value
        or "%" in parsed.netloc
    ):
        raise ValueError("Expected an absolute HTTPS URL without credentials, query or fragment.")
    if parsed.port == 0:
        raise ValueError("Expected an HTTPS URL with a valid port.")
    return parsed.netloc, parsed.path


@dataclass(frozen=True, slots=True)
class ProtectedResource:
    resource: str
    issuer: str
    browse_scope: str
    allowed_origins: frozenset[str] = frozenset()
    additional_scopes: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if _https_parts(self.resource)[1] != "/mcp":
            raise ValueError("The protected resource URL must end with /mcp.")
        _https_parts(self.issuer)
        if not _SCOPE.fullmatch(self.browse_scope):
            raise ValueError("Invalid browsing scope.")
        if any(not _SCOPE.fullmatch(scope) for scope in self.additional_scopes):
            raise ValueError("Invalid additional scope.")
        for origin in self.allowed_origins:
            if _https_parts(origin)[1]:
                raise ValueError("Allowed origins must have no path.")


class Introspection:
    """Verify opaque access tokens at a configured RFC 7662 HTTPS endpoint."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        endpoint: str,
        config: ProtectedResource,
        client_id: str,
        secret: str,
        *,
        clock: Callable[[], float] = time,
    ) -> None:
        _https_parts(endpoint)
        if not client_id.strip() or not secret:
            raise ValueError("Missing introspection credentials.")
        self._client = client
        self._endpoint = endpoint
        self._config = config
        self._auth = httpx.BasicAuth(quote_plus(client_id), quote_plus(secret))
        self._clock = clock

    async def __call__(self, token: str) -> VerifiedAccess | None:
        try:
            async with self._client.stream(
                "POST",
                self._endpoint,
                data={"token": token, "token_type_hint": "access_token"},
                headers={"Accept": "application/json", "Accept-Encoding": "identity"},
                auth=self._auth,
                follow_redirects=False,
            ) as reply:
                if (
                    reply.status_code != 200
                    or reply.headers.get("content-type", "").partition(";")[0] != "application/json"
                    or reply.headers.get("content-encoding", "identity").lower() != "identity"
                ):
                    raise VerificationUnavailable
                data = bytearray()
                async for chunk in reply.aiter_bytes(chunk_size=4096):
                    if len(data) + len(chunk) > _MAX_INTROSPECTION_BYTES:
                        raise VerificationUnavailable
                    data.extend(chunk)
                claims = json.loads(data)
        except (httpx.HTTPError, ValueError, RecursionError, OverflowError):
            raise VerificationUnavailable from None
        if not isinstance(claims, dict) or claims.get("active") is not True:
            return None
        now = self._clock()
        exp, nbf = claims.get("exp"), claims.get("nbf", 0)
        issuer, subject, client_id = (claims.get("iss"), claims.get("sub"), claims.get("client_id"))
        audience, scope = claims.get("aud"), claims.get("scope")
        token_type = claims.get("token_type")
        audiences = audience if isinstance(audience, list) else [audience]
        if (
            not isinstance(exp, (int, float))
            or not isinstance(nbf, (int, float))
            or isinstance(exp, bool)
            or isinstance(nbf, bool)
            or not 0 <= nbf <= now < exp <= 2**63 - 1
            or issuer != self._config.issuer
            or not isinstance(token_type, str)
            or token_type.lower() != "bearer"
            or not isinstance(subject, str)
            or not isinstance(client_id, str)
            or not all(isinstance(value, str) for value in audiences)
            or self._config.resource not in audiences
            or not isinstance(scope, str)
        ):
            return None
        scopes = frozenset(scope.split())
        if not all(_SCOPE.fullmatch(value) for value in scopes):
            return None
        return VerifiedAccess(
            self._config.issuer, subject, client_id, self._config.resource, scopes
        )


def protected_resource_app(
    config: ProtectedResource,
    verify: VerifyAccess,
    dispatch: DispatchAccess,
    *,
    allow_sessions: bool = False,
) -> ASGIApp:
    """Advertise OAuth metadata and give authenticated requests to a dispatcher.

    The verifier checks signature or introspection, expiry, revocation and token type.
    The dispatcher resolves the verified issuer/subject/client to an allowed library owner
    and checks operation scopes. It must never share browsing state across principals.
    Only the trusted deployment boundary may set the ASGI scheme and Host.
    """
    host, path = _https_parts(config.resource)
    metadata_path = "/.well-known/oauth-protected-resource" + path
    metadata_url = "https://" + host + metadata_path
    challenge = f'Bearer resource_metadata="{metadata_url}", scope="{config.browse_scope}"'

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return

        headers = Headers(scope=scope)

        async def respond(status: int, authenticate: str = "") -> None:
            response_headers = {"Cache-Control": "no-store"}
            if authenticate:
                response_headers["WWW-Authenticate"] = authenticate
            if status == 405:
                response_headers["Allow"] = "POST, DELETE" if allow_sessions else "POST"
            await Response(status_code=status, headers=response_headers)(scope, receive, send)

        origin = headers.getlist("origin")
        if (
            scope.get("scheme") != "https"
            or headers.getlist("host") != [host]
            or (origin and (len(origin) != 1 or origin[0] not in config.allowed_origins))
        ):
            await respond(403)
            return
        if scope.get("query_string"):
            await respond(400)
            return
        if scope["path"] == metadata_path and scope["method"] == "GET":
            await JSONResponse(
                {
                    "resource": config.resource,
                    "authorization_servers": [config.issuer],
                    "bearer_methods_supported": ["header"],
                    "scopes_supported": sorted({config.browse_scope} | config.additional_scopes),
                },
                headers={"Cache-Control": "no-store"},
            )(scope, receive, send)
            return
        if scope["path"] != path:
            await respond(404)
            return
        if scope["method"] not in ({"POST", "DELETE"} if allow_sessions else {"POST"}):
            await respond(405)
            return
        if not allow_sessions and "mcp-session-id" in headers:
            await respond(400)
            return

        authorization = headers.getlist("authorization")
        if not authorization:
            await respond(401, challenge)
            return
        if len(authorization) != 1 or len(authorization[0]) > _MAX_AUTHORIZATION:
            await respond(401, challenge + ', error="invalid_token"')
            return
        match = _BEARER.fullmatch(authorization[0])
        if not match:
            await respond(401, challenge + ', error="invalid_token"')
            return

        async def verify_bearer() -> VerifiedAccess | None:
            async with asyncio.timeout(_VERIFY_TIMEOUT):
                return await verify(match[1])

        try:
            access = await verify_bearer()
        except (TimeoutError, VerificationUnavailable):
            await respond(503)
            return
        if (
            access is None
            or access.issuer != config.issuer
            or access.resource != config.resource
            or not access.subject.strip()
            or not access.client_id.strip()
        ):
            await respond(401, challenge + ', error="invalid_token"')
            return
        if config.browse_scope not in access.scopes:
            await respond(403, challenge + ', error="insufficient_scope"')
            return
        clean = dict(scope)
        clean["headers"] = [
            (name, value) for name, value in scope["headers"] if name.lower() != b"authorization"
        ]

        request_active = True

        async def recheck(required_scopes: frozenset[str]) -> None:
            if not request_active or not required_scopes <= access.scopes:
                raise VerificationUnavailable
            try:
                current = await verify_bearer()
            except TimeoutError:
                raise VerificationUnavailable from None
            if not request_active or current != access:
                raise VerificationUnavailable

        token = _request_access.set(recheck)
        try:
            await dispatch(access, clean, receive, send)
        finally:
            request_active = False
            _request_access.reset(token)

    return app


def linked_browse_app(
    config: ProtectedResource,
    verify: VerifyAccess,
    owners: Mapping[tuple[str, str], ASGIApp],
    *,
    required_scopes: Mapping[tuple[str, str], frozenset[str]] | None = None,
) -> ASGIApp:
    """Keep each linked subject/client pair on its own stateful MCP application."""
    apps = dict(owners)
    per_principal = dict(required_scopes or {})
    if not apps or len({id(app) for app in apps.values()}) != len(apps):
        raise ValueError("Each linked principal requires a separate MCP application.")
    if not per_principal.keys() <= apps.keys() or any(
        not (scopes <= config.additional_scopes) for scopes in per_principal.values()
    ):
        raise ValueError("Required scopes must belong to a linked principal and resource.")

    async def dispatch(access: VerifiedAccess, scope: Scope, receive: Receive, send: Send) -> None:
        key = (access.subject, access.client_id)
        target = apps.get(key)
        if target is None:
            await Response(status_code=403, headers={"Cache-Control": "no-store"})(
                scope, receive, send
            )
            return
        grants = per_principal.get(key, frozenset())
        if not grants <= access.scopes:
            requested = " ".join(sorted(grants | {config.browse_scope}))
            await Response(
                status_code=403,
                headers={
                    "Cache-Control": "no-store",
                    "WWW-Authenticate": f'Bearer error="insufficient_scope", scope="{requested}"',
                },
            )(scope, receive, send)
            return
        await target(scope, receive, send)

    return protected_resource_app(config, verify, dispatch, allow_sessions=True)
