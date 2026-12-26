"""Private operator HTTP surface. Wire data never includes stored credentials."""

import json
import secrets
from collections import deque
from hmac import compare_digest
from pathlib import Path
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp

from sunhive_immich.application.accounts import Accounts
from sunhive_immich.application.oauth import LocalUsers
from sunhive_immich.domain.accounts import AccountLink, Connection, VerifiedAccount
from sunhive_immich.domain.oauth import LocalUser
from sunhive_immich.domain.photos import Unavailable

_COOKIE = "sunhive_admin"
_SESSION_SECONDS = 900
_MAX_BODY = 8192
_SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'; worker-src 'none'"
    ),
}
_Secret = Annotated[str, Field(min_length=1, max_length=4096, repr=False)]
_Host = Annotated[str, Field(min_length=1, max_length=260)]
_Capability = Literal["edit", "albums", "assets", "metadata"]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Login(_Body):
    password: _Secret


class _User(_Body):
    username: Annotated[str, Field(min_length=3, max_length=64)]
    password: Annotated[str, Field(min_length=16, max_length=256, repr=False)]


class _Key(_Body):
    key: _Secret


class _Test(_Key):
    host: _Host


class _Connection(_Test):
    label: Annotated[str, Field(min_length=1, max_length=128)]
    expected_owner: UUID


class _Link(_Body):
    subject: Annotated[str, Field(min_length=1, max_length=512)]
    client_id: Annotated[str, Field(min_length=1, max_length=512)]
    connection_id: UUID
    capabilities: Annotated[frozenset[_Capability], Field(max_length=4)]


def _hostname(raw: str) -> str:
    if raw != raw.strip() or any(char in raw for char in ("?", "#", "\\", "%")):
        raise Unavailable
    parsed = urlsplit(raw if "://" in raw else f"https://{raw}")
    if parsed.scheme != "https" or parsed.hostname != parsed.netloc or parsed.path not in ("", "/"):
        raise Unavailable
    return parsed.netloc


def _verified(value: VerifiedAccount | Connection) -> dict[str, object]:
    return {
        "owner": str(value.owner),
        "permissions": sorted(value.permissions),
        "version": value.version,
    }


def _connection(value: Connection) -> dict[str, object]:
    return _verified(value) | {
        "id": str(value.id),
        "label": value.label,
        "host": value.host,
        "enabled": value.enabled,
        "revision": value.revision,
    }


def _link(value: AccountLink) -> dict[str, object]:
    return {
        "id": str(value.id),
        "subject": value.subject,
        "client_id": value.client_id,
        "connection_id": str(value.connection_id),
        "capabilities": sorted(value.capabilities),
        "enabled": value.enabled,
        "revision": value.revision,
    }


def _user(user: LocalUser) -> dict[str, object]:
    return {"subject": user.subject, "username": user.username, "enabled": user.enabled}


async def _payload[T: _Body](request: Request, model: type[T]) -> T:
    if request.headers.get("content-type", "").partition(";")[0].lower() != "application/json":
        raise Unavailable
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > _MAX_BODY:
            raise Unavailable
        data.extend(chunk)
    return model.model_validate(json.loads(data))


def admin_app(
    accounts: Accounts,
    origin: str,
    password: str,
    dist: Path,
    *,
    users: LocalUsers | None = None,
    path_prefix: Literal["", "/admin"] = "",
) -> ASGIApp:
    parsed = urlsplit(origin)
    secure = parsed.scheme == "https"
    if (
        len(password) < 24
        or (path_prefix and (path_prefix != "/admin" or not secure))
        or parsed.username is not None
        or not parsed.hostname
        or origin != f"{parsed.scheme}://{parsed.netloc}"
        or (not secure and (parsed.scheme != "http" or parsed.hostname != "127.0.0.1"))
    ):
        raise Unavailable
    cookie = "__Secure-" + _COOKIE if secure else _COOKIE
    home = path_prefix + "/"
    session_path = path_prefix + "/api/session"
    sessions: dict[str, tuple[str, float]] = {}
    attempts: deque[float] = deque(maxlen=12)

    def session(request: Request) -> str | None:
        token = request.cookies.get(cookie, "")
        entry = sessions.get(token)
        if entry is None:
            return None
        if entry[1] <= monotonic():
            sessions.pop(token, None)
            return None
        return entry[0]

    async def session_route(request: Request) -> Response:
        csrf = session(request)
        if request.method == "GET":
            return JSONResponse(
                {"authenticated": True, "csrf": csrf} if csrf else {"authenticated": False}
            )
        if request.method == "DELETE":
            sessions.pop(request.cookies.get(cookie, ""), None)
            response = JSONResponse({"authenticated": False})
            response.delete_cookie(
                cookie, path=home, secure=secure, httponly=True, samesite="strict"
            )
            return response
        now = monotonic()
        while attempts and attempts[0] <= now - 60:
            attempts.popleft()
        if len(attempts) == attempts.maxlen:
            return JSONResponse({"error": "Try again in a minute."}, status_code=429)
        attempts.append(now)
        entered = await _payload(request, _Login)
        if not compare_digest(entered.password.encode(), password.encode()):
            return JSONResponse({"error": "Sign-in failed."}, status_code=401)
        attempts.clear()
        sessions.pop(request.cookies.get(cookie, ""), None)
        for expired, (_, deadline) in tuple(sessions.items()):
            if deadline <= now:
                del sessions[expired]
        if len(sessions) >= 16:
            del sessions[next(iter(sessions))]
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        sessions[token] = (csrf, now + _SESSION_SECONDS)
        response = JSONResponse({"authenticated": True, "csrf": csrf})
        response.set_cookie(
            cookie,
            token,
            path=home,
            max_age=_SESSION_SECONDS,
            secure=secure,
            httponly=True,
            samesite="strict",
        )
        return response

    async def snapshot(_: Request) -> Response:
        value = await accounts.snapshot()
        extra = {"users": [_user(item) for item in await users.list()]} if users else {}
        return JSONResponse(
            {
                **extra,
                "connections": [_connection(item) for item in value.connections],
                "links": [_link(item) for item in value.links],
                "activity": [
                    {"action": item.action, "target": str(item.target), "at": item.at.isoformat()}
                    for item in value.activity
                ],
            }
        )

    async def test_connection(request: Request) -> Response:
        value = await _payload(request, _Test)
        return JSONResponse(
            _verified(await accounts.test_connection(_hostname(value.host), value.key))
        )

    async def add_connection(request: Request) -> Response:
        value = await _payload(request, _Connection)
        saved = await accounts.add_connection(
            value.label, _hostname(value.host), value.key, value.expected_owner
        )
        return JSONResponse(_connection(saved), status_code=201)

    async def rotate(request: Request) -> Response:
        value = await _payload(request, _Key)
        return JSONResponse(
            _connection(await accounts.rotate_key(request.path_params["id"], value.key))
        )

    async def disable_connection(request: Request) -> Response:
        await accounts.disable_connection(request.path_params["id"])
        return JSONResponse({})

    async def add_link(request: Request) -> Response:
        value = await _payload(request, _Link)
        if users is not None and not any(
            item.enabled and item.subject == value.subject for item in await users.list()
        ):
            raise Unavailable
        saved = await accounts.add_link(
            value.subject, value.client_id, value.connection_id, value.capabilities
        )
        return JSONResponse(_link(saved), status_code=201)

    async def disable_link(request: Request) -> Response:
        await accounts.disable_link(request.path_params["id"])
        return JSONResponse({})

    async def add_user(request: Request) -> Response:
        if users is None:
            return Response(status_code=404)
        data = await _payload(request, _User)
        return JSONResponse(_user(await users.add(data.username, data.password)), status_code=201)

    async def disable_user(request: Request) -> Response:
        if users is None:
            return Response(status_code=404)
        await users.disable(str(request.path_params["id"]))
        return JSONResponse({})

    async def page(_: Request) -> Response:
        return FileResponse(dist / "index.html")

    async def canonical_page(_: Request) -> Response:
        return RedirectResponse(home, status_code=308)

    app = Starlette(
        routes=[
            Route(session_path, session_route, methods=["GET", "POST", "DELETE"]),
            Route(path_prefix + "/api/accounts", snapshot),
            Route(path_prefix + "/api/users", add_user, methods=["POST"]),
            Route(path_prefix + "/api/users/{id:uuid}/disable", disable_user, methods=["POST"]),
            Route(path_prefix + "/api/connections/test", test_connection, methods=["POST"]),
            Route(path_prefix + "/api/connections", add_connection, methods=["POST"]),
            Route(path_prefix + "/api/connections/{id:uuid}/rotate", rotate, methods=["POST"]),
            Route(
                path_prefix + "/api/connections/{id:uuid}/disable",
                disable_connection,
                methods=["POST"],
            ),
            Route(path_prefix + "/api/links", add_link, methods=["POST"]),
            Route(path_prefix + "/api/links/{id:uuid}/disable", disable_link, methods=["POST"]),
            Mount(path_prefix + "/assets", app=StaticFiles(directory=dist / "assets")),
            Route(home, page),
            *([Route(path_prefix, canonical_page)] if path_prefix else []),
        ]
    )
    app.router.redirect_slashes = False

    async def protect(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.headers.getlist("host") != [parsed.netloc]:
            return Response(status_code=400, headers=_SECURITY_HEADERS)
        path = request.scope["path"]
        if path != path_prefix and not path.startswith(home):
            return Response(status_code=404, headers=_SECURITY_HEADERS)
        csrf = session(request)
        mutating = request.method not in {"GET", "HEAD"}
        login = path == session_path and request.method == "POST"
        if mutating and request.headers.getlist("origin") != [origin]:
            return JSONResponse(
                {"error": "Request origin rejected."}, status_code=403, headers=_SECURITY_HEADERS
            )
        if path.startswith(home + "api/") and path != session_path and csrf is None:
            return JSONResponse(
                {"error": "Sign in to continue."}, status_code=401, headers=_SECURITY_HEADERS
            )
        if (
            mutating
            and not login
            and (
                csrf is None
                or not compare_digest(
                    request.headers.get("x-csrf-token", "").encode(), csrf.encode()
                )
            )
        ):
            return JSONResponse(
                {"error": "Session verification failed."},
                status_code=403,
                headers=_SECURITY_HEADERS,
            )
        try:
            response = await call_next(request)
        except (Unavailable, ValueError, ValidationError):
            response = JSONResponse(
                {"error": "The request could not be verified or completed."}, status_code=400
            )
        response.headers.update(_SECURITY_HEADERS)
        return response

    app.add_middleware(BaseHTTPMiddleware, dispatch=protect)
    return app
