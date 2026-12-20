"""Opt-in local Streamable HTTP for the synthetic, single-principal demo."""

import os
import re
from secrets import compare_digest

import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

HOST = "127.0.0.1"
PORT = 8765


def http_app(app: FastMCP, token: str) -> ASGIApp:
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
        raise ValueError("Set SUNHIVE_DEMO_TOKEN to a fresh URL-safe random secret.")
    expected = f"Bearer {token}".encode("ascii")
    app.settings.json_response = True
    app.settings.stateless_http = False
    app.settings.max_request_body_size = 65536
    app.settings.session_idle_timeout = 300
    app.settings.max_sessions = 8
    inner = app.streamable_http_app()

    async def guard(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await inner(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return

        headers = Headers(scope=scope)
        peer = scope.get("client")
        if (
            not peer
            or peer[0] != HOST
            or headers.getlist("host") != [f"{HOST}:{PORT}"]
            or "origin" in headers
            or scope.get("query_string")
            or scope["path"] != "/mcp"
        ):
            await Response(status_code=403)(scope, receive, send)
            return

        credentials = headers.getlist("authorization")
        if len(credentials) != 1 or not compare_digest(credentials[0].encode("latin1"), expected):
            await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(
                scope, receive, send
            )
            return

        # The SDK does not need the demo secret. Strip it before request processing.
        clean = dict(scope)
        clean["headers"] = [(k, v) for k, v in scope["headers"] if k.lower() != b"authorization"]
        await inner(clean, receive, send)

    return guard


async def run_http(app: FastMCP) -> None:
    guarded = http_app(app, os.environ.get("SUNHIVE_DEMO_TOKEN", ""))
    config = uvicorn.Config(
        guarded,
        host=HOST,
        port=PORT,
        ws="none",
        proxy_headers=False,
        access_log=False,
        log_level="error",
        limit_concurrency=16,
        timeout_graceful_shutdown=5,
    )
    await uvicorn.Server(config).serve()
