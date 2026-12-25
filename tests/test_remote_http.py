import asyncio
from contextlib import AsyncExitStack
from dataclasses import replace
from urllib.parse import parse_qs

import httpx
import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.mcp_server import server
from sunhive_immich.adapters.remote_http import (
    Introspection,
    ProtectedResource,
    VerificationUnavailable,
    VerifiedAccess,
    linked_browse_app,
    protected_resource_app,
    recheck_request_access,
)
from sunhive_immich.adapters.remote_profile import RemoteSettings
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.processing import Processor
from sunhive_immich.domain.photos import Scope as PhotoScope
from sunhive_immich.domain.photos import Unavailable

CONFIG = ProtectedResource(
    "https://mcp.example.invalid/mcp",
    "https://identity.example.invalid",
    "photo.read",
    frozenset({"https://client.example.invalid"}),
)
VALID = VerifiedAccess(
    CONFIG.issuer, "first", "client", CONFIG.resource, frozenset({CONFIG.browse_scope})
)


def test_introspection_rejects_inactive_expired_and_malformed_tokens():
    async def scenario():
        endpoint = "https://identity.example.invalid/introspect"
        current: dict[str, object] = {
            "active": True,
            "exp": 5000,
            "nbf": 100,
            "iss": CONFIG.issuer,
            "sub": VALID.subject,
            "client_id": VALID.client_id,
            "aud": [CONFIG.resource],
            "scope": CONFIG.browse_scope,
            "token_type": "Bearer",
        }
        claims = dict(current)
        status = 200

        def upstream(request: httpx.Request) -> httpx.Response:
            assert str(request.url) == endpoint and request.method == "POST"
            assert request.headers["Authorization"].startswith("Basic ")
            assert parse_qs(request.content.decode()) == {
                "token": ["fixture-token"],
                "token_type_hint": ["access_token"],
            }
            if status == 302:
                return httpx.Response(302, headers={"Location": "https://other.example.invalid"})
            return httpx.Response(status, json=claims)

        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            verify = Introspection(
                client, endpoint, CONFIG, "private-client", "secret", clock=lambda: 1000
            )
            assert await verify("fixture-token") == VALID
            for invalid in (
                {"active": False},
                {"active": 1},
                {"exp": 1000},
                {"nbf": 1001},
                {"iss": "https://other.example.invalid"},
                {"aud": ["https://other.example.invalid"]},
                {"token_type": []},
                {"token_type": "id_token"},
                {"scope": 'read"'},
            ):
                claims = current | invalid
                assert await verify("fixture-token") is None
            status = 302
            with pytest.raises(VerificationUnavailable):
                await verify("fixture-token")
            status = 200
            claims = current | {"oversized": "x" * 35_000}
            with pytest.raises(VerificationUnavailable):
                await verify("fixture-token")

    asyncio.run(scenario())


def test_linked_principals_cannot_reuse_another_mcp_session():
    async def scenario():
        async def verify(token: str) -> VerifiedAccess | None:
            return replace(VALID, subject=token)

        async with AsyncExitStack() as stack:
            owners = {}
            for subject in ("first", "second"):
                app = FastMCP(
                    "fixture",
                    json_response=True,
                    transport_security=TransportSecuritySettings(
                        allowed_hosts=["mcp.example.invalid"]
                    ),
                )
                owners[subject, VALID.client_id] = app.streamable_http_app()
                await stack.enter_async_context(app.session_manager.run())
            transport = httpx.ASGITransport(app=linked_browse_app(CONFIG, verify, owners))
            async with httpx.AsyncClient(transport=transport) as client:
                payload = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "fixture", "version": "1"},
                    },
                }
                shared = {"Accept": "application/json, text/event-stream"}
                initialized = await client.post(
                    CONFIG.resource,
                    headers={**shared, "Authorization": "Bearer first"},
                    json=payload,
                )
                assert initialized.status_code == 200
                reused = await client.post(
                    CONFIG.resource,
                    headers={
                        **shared,
                        "Authorization": "Bearer second",
                        "Mcp-Session-Id": initialized.headers["mcp-session-id"],
                        "MCP-Protocol-Version": "2025-06-18",
                    },
                    json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                )
                assert reused.status_code == 404
                unlinked = await client.post(
                    CONFIG.resource,
                    headers={**shared, "Authorization": "Bearer unlinked"},
                    json=payload,
                )
                assert unlinked.status_code == 403

    asyncio.run(scenario())


def test_remote_writer_keeps_selections_across_calls_only_for_linked_principal():
    async def scenario():
        edit_scopes = frozenset({"photo.edit", "photo.publish"})
        config = replace(CONFIG, additional_scopes=edit_scopes)

        async def verify(token):
            subject, client_id = token.split(".")
            return replace(
                VALID, subject=subject, client_id=client_id, scopes=VALID.scopes | edit_scopes
            )

        async def check():
            await recheck_request_access()
            await library.access()

        async with AsyncExitStack() as stack:
            upstream = await stack.enter_async_context(
                httpx.AsyncClient(
                    base_url="https://demo.invalid/api/", transport=httpx.MockTransport(Demo())
                )
            )
            library = Immich(upstream)
            renderer = Renderer()
            owners = {}
            for principal in (("first", "client"), ("second", "client"), ("first", "other")):
                app = server(
                    Browse(library, renderer, PhotoScope(OWNER)),
                    processor=Processor(renderer),
                    extensions=lambda *_: None,
                    writer_check=check,
                    writer_tools=frozenset({"search_photos", "asset_preview"}),
                    principal_bound=True,
                )
                app.settings.json_response = True
                app.settings.transport_security = TransportSecuritySettings(
                    allowed_hosts=["mcp.example.invalid"]
                )
                owners[principal] = app.streamable_http_app()
                await stack.enter_async_context(app.session_manager.run())
            transport = httpx.ASGITransport(
                app=linked_browse_app(
                    config, verify, owners, required_scopes=dict.fromkeys(owners, edit_scopes)
                )
            )
            async with httpx.AsyncClient(transport=transport) as client:

                async def call(token, name, arguments):
                    response = await client.post(
                        config.resource,
                        headers={
                            "Authorization": f"Bearer {token}",
                            "Accept": "application/json, text/event-stream",
                        },
                        json={
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "tools/call",
                            "params": {"name": name, "arguments": arguments},
                        },
                    )
                    assert response.status_code == 200
                    assert "mcp-session-id" not in response.headers
                    return response.json()["result"]

                page = await call("first.client", "search_photos", {"limit": 1})
                selection = {"sheet": page["structuredContent"]["sheet"], "number": 1}
                for token in ("second.client", "first.other"):
                    assert (await call(token, "asset_preview", selection))["isError"]
                original = await call("first.client", "asset_preview", selection)
                assert not original["isError"]
                assert original["content"][0]["type"] == "image"

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["revoked", "scope", "outage"])
def test_request_held_for_review_rechecks_access_before_continuing(change):
    async def scenario():
        review_started, review_finished = asyncio.Event(), asyncio.Event()
        initial = replace(VALID, scopes=VALID.scopes | {"photo.edit"})
        access = initial
        in_review = False
        dispatched = []

        async def verify(token):
            if token == "other":
                return replace(initial, subject="other")
            assert token == "reviewed"
            if in_review and change == "outage":
                raise TimeoutError
            return access

        async def respond(scope, receive, send):
            try:
                await recheck_request_access()
            except VerificationUnavailable:
                response = JSONResponse({"authorized": False}, status_code=403)
            else:
                dispatched.append(True)
                response = JSONResponse({"authorized": True})
            await response(scope, receive, send)

        async def hold_for_review(scope, receive, send):
            review_started.set()
            await review_finished.wait()
            await respond(scope, receive, send)

        config = replace(CONFIG, additional_scopes=frozenset({"photo.edit"}))
        guarded = linked_browse_app(
            config, verify, {("first", "client"): hold_for_review, ("other", "client"): respond}
        )
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=guarded)) as client:
            request = asyncio.create_task(
                client.post(config.resource, headers={"Authorization": "Bearer reviewed"})
            )
            await review_started.wait()
            in_review = True
            if change == "revoked":
                access = None
            elif change == "scope":
                access = VALID
            other = await client.post(config.resource, headers={"Authorization": "Bearer other"})
            assert other.json() == {"authorized": True}
            review_finished.set()
            response = await request
            assert response.status_code == 403 and response.json() == {"authorized": False}
            assert dispatched == [True]
        with pytest.raises(VerificationUnavailable):
            await recheck_request_access()

    asyncio.run(scenario())


def test_config_rejects_ambiguous_and_unsafe_urls():
    for url in (
        "http://example.invalid/mcp",
        "https://name@example.invalid/mcp",
        "https://example.invalid/mcp?token=bad",
        "https://example.invalid/mcp#",
        "https://example.invalid/not-mcp",
    ):
        with pytest.raises(ValueError):
            replace(CONFIG, resource=url)
    with pytest.raises(ValueError):
        replace(CONFIG, allowed_origins=frozenset({"https://client.example.invalid/path"}))
    with pytest.raises(ValueError):
        replace(CONFIG, browse_scope='read"')


def test_linked_writer_scope_is_required_again_for_each_session_request():
    async def scenario():
        writer_scopes = frozenset({"photo.edit", "photo.publish"})
        config = replace(CONFIG, additional_scopes=writer_scopes)
        principal = (VALID.subject, VALID.client_id)
        access = replace(VALID, scopes=VALID.scopes | writer_scopes)

        async def verify(token: str) -> VerifiedAccess | None:
            return access

        async def target(scope: Scope, receive: Receive, send: Send) -> None:
            await JSONResponse({"accepted": True})(scope, receive, send)

        app = linked_browse_app(
            config, verify, {principal: target}, required_scopes={principal: writer_scopes}
        )
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            headers = {"Authorization": "Bearer writer", "Mcp-Session-Id": "writer-session"}
            allowed = await client.post(config.resource, headers=headers)
            assert allowed.json() == {"accepted": True}
            access = replace(access, scopes=access.scopes - {"photo.publish"})
            denied = await client.post(config.resource, headers=headers)
            assert denied.status_code == 403
            challenge = denied.headers["www-authenticate"]
            assert 'error="insufficient_scope"' in challenge and "photo.publish" in challenge

    asyncio.run(scenario())


def test_only_explicit_linked_profiles_with_absolute_secret_paths_are_accepted():
    header = (
        b'resource = "https://mcp.example.invalid/mcp"\n'
        b'issuer = "https://identity.example.invalid"\n'
        b'introspection_endpoint = "https://identity.example.invalid/introspect"\n'
        b'introspection_client_id = "gallery-verifier"\n'
        b'introspection_secret_file = "/private/oauth-secret"\n'
        b'tls_cert_file = "/private/tls.crt"\n'
        b'tls_key_file = "/private/tls.key"\n'
    )
    actor = (
        b'[[principals]]\nsubject = "fixture-owner"\nclient_id = "fixture-client"\n'
        b'profile = "/private/profile.toml"\n'
    )
    assert RemoteSettings.parse(header + actor).principals[0].subject == "fixture-owner"
    for invalid in (
        header,
        header + actor + actor,
        header + actor.replace(b"/private/profile.toml", b"profile.toml"),
        header + actor + b"unknown_mode = true\n",
        header.replace(b"/private/oauth-secret", b"oauth-secret") + actor,
    ):
        with pytest.raises(Unavailable):
            RemoteSettings.parse(invalid)


def test_metadata_and_blocked_transport_cannot_invoke_verifier():
    async def scenario():
        async def verify(token: str) -> VerifiedAccess | None:
            pytest.fail("Boundary request unexpectedly reached the verifier")

        async def dispatch(
            access: VerifiedAccess, scope: Scope, receive: Receive, send: Send
        ) -> None:
            pytest.fail("Boundary request unexpectedly reached the dispatcher")

        client_base = CONFIG.resource.removesuffix("/mcp")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=protected_resource_app(CONFIG, verify, dispatch)),
            base_url=client_base,
        ) as client:
            metadata = await client.get("/.well-known/oauth-protected-resource/mcp")
            assert metadata.json() == {
                "resource": CONFIG.resource,
                "authorization_servers": [CONFIG.issuer],
                "scopes_supported": [CONFIG.browse_scope],
                "bearer_methods_supported": ["header"],
            }
            response = await client.post("/mcp")
            assert response.status_code == 401
            assert (
                f'{client_base}/.well-known/oauth-protected-resource/mcp"'
                in (response.headers["www-authenticate"])
            )
            for headers in (
                {"Origin": "https://evil.example.invalid"},
                {"Origin": "null"},
                {"Host": "evil.example.invalid"},
            ):
                assert (await client.post("/mcp", headers=headers)).status_code == 403
            assert (
                await client.post(CONFIG.resource.replace("https:", "http:"))
            ).status_code == 403
            assert (await client.get("/mcp")).status_code == 405
            assert (await client.post("/mcp?access_token=bad")).status_code == 400
            assert (
                await client.post("/mcp", headers={"Mcp-Session-Id": "preexisting"})
            ).status_code == 400
            assert (
                await client.post(
                    "/mcp",
                    headers=[("Authorization", "Bearer first"), ("Authorization", "Bearer second")],
                )
            ).status_code == 401
            assert (await client.post("/wrong")).status_code == 404

    asyncio.run(scenario())


def test_verified_requests_are_rechecked_and_only_pass_typed_identity():
    async def scenario():
        access_by_token = {
            "first": VALID,
            "second": replace(VALID, subject="second"),
            "audience": replace(VALID, resource="https://other.example.invalid/mcp"),
            "issuer": replace(VALID, issuer="https://other.example.invalid"),
            "scope": replace(VALID, scopes=frozenset()),
            "subject": replace(VALID, subject=" "),
            "client": replace(VALID, client_id=""),
        }

        async def verify(token: str) -> VerifiedAccess | None:
            if token == "outage":
                raise VerificationUnavailable
            return access_by_token.get(token)

        async def dispatch(
            access: VerifiedAccess, scope: Scope, receive: Receive, send: Send
        ) -> None:
            assert "authorization" not in Headers(scope=scope)
            await JSONResponse({"subject": access.subject})(scope, receive, send)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=protected_resource_app(CONFIG, verify, dispatch))
        ) as client:

            async def request(token: str) -> httpx.Response:
                return await client.post(
                    CONFIG.resource,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Origin": "https://client.example.invalid",
                        "X-User-Id": "injected",
                    },
                )

            for token in ("audience", "issuer", "subject", "client", "unknown"):
                response = await request(token)
                assert response.status_code == 401
                assert 'error="invalid_token"' in response.headers["www-authenticate"]
            response = await request("scope")
            assert response.status_code == 403
            assert 'error="insufficient_scope"' in response.headers["www-authenticate"]
            assert (await request("outage")).status_code == 503
            assert (await request("first")).json() == {"subject": "first"}
            assert (await request("second")).json() == {"subject": "second"}
            del access_by_token["first"]
            assert (await request("first")).status_code == 401

    asyncio.run(scenario())
