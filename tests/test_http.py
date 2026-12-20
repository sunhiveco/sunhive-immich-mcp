import asyncio
from secrets import token_urlsafe

import httpx
import pytest

from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.http_server import http_app
from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.mcp_server import server
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.browse import Browse
from sunhive_immich.domain.photos import Scope


def test_http_session_isolation_and_authentication():
    async def scenario():
        token = token_urlsafe(32)
        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(Demo())
        ) as upstream:
            app = server(Browse(Immich(upstream), Renderer(), Scope(OWNER)))
            with pytest.raises(ValueError):
                http_app(app, "")
            transport = httpx.ASGITransport(app=http_app(app, token))
            async with (
                asyncio.timeout(30),
                app.session_manager.run(),
                httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8765") as client,
            ):
                assert (await client.get("/mcp")).status_code == 401
                assert (await client.delete("/mcp")).status_code == 401
                assert (
                    await client.post("/mcp", headers={"Authorization": "Bearer wrong"})
                ).status_code == 401
                client.headers.update(
                    {
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json, text/event-stream",
                    }
                )
                for bad in ({"Origin": "https://demo.invalid"}, {"Host": "demo.invalid"}):
                    assert (await client.get("/mcp", headers=bad)).status_code == 403
                assert (await client.get("/mcp?token=invalid")).status_code == 403

                async def initialize():
                    response = await client.post(
                        "/mcp",
                        json={
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "initialize",
                            "params": {
                                "protocolVersion": "2025-06-18",
                                "capabilities": {},
                                "clientInfo": {"name": "demo", "version": "1"},
                            },
                        },
                    )
                    assert response.status_code == 200
                    session = {
                        "Mcp-Session-Id": response.headers["mcp-session-id"],
                        "MCP-Protocol-Version": response.json()["result"]["protocolVersion"],
                    }
                    ready = await client.post(
                        "/mcp",
                        headers=session,
                        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                    )
                    assert ready.status_code == 202
                    return session

                async def call(session, request_id, name, arguments):
                    response = await client.post(
                        "/mcp",
                        headers=session,
                        json={
                            "jsonrpc": "2.0",
                            "id": request_id,
                            "method": "tools/call",
                            "params": {"name": name, "arguments": arguments},
                        },
                    )
                    assert response.status_code == 200
                    assert token not in response.text
                    return response.json()["result"]

                first, second = await initialize(), await initialize()
                assert first != second
                result = await call(first, 2, "search_photos", {"text": "sunset"})
                args = {"sheet": result["structuredContent"]["sheet"], "number": 1}
                denied = await call(second, 2, "asset_preview", args)
                assert denied["isError"] and args["sheet"] not in str(denied)
                allowed = await call(first, 3, "asset_preview", args)
                assert allowed["content"][0]["type"] == "image"

    asyncio.run(scenario())
