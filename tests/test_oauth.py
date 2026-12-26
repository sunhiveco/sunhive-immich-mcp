"""Standalone OAuth through HTTPS-shaped ASGI calls and real disposable databases."""

import asyncio
import json
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from starlette.responses import JSONResponse

from sunhive_immich.adapters.admin_http import admin_app
from sunhive_immich.adapters.cimd import ClientDirectory, read_document
from sunhive_immich.adapters.database.sqlite.accounts import AccountRepository
from sunhive_immich.adapters.database.sqlite.oauth import SQLiteOAuth
from sunhive_immich.adapters.oauth_http import local_verifier, standalone_oauth_app
from sunhive_immich.adapters.remote_http import ProtectedResource, linked_browse_app
from sunhive_immich.adapters.remote_profile import RemoteSettings
from sunhive_immich.application.accounts import Accounts
from sunhive_immich.application.oauth import SCOPES, LocalUsers, OAuth
from sunhive_immich.domain.accounts import Connection
from sunhive_immich.domain.oauth import proof_challenge
from sunhive_immich.domain.photos import Unavailable

ISSUER = "https://mcp.example.test"
RESOURCE = ISSUER + "/mcp"
CLIENT_A = "https://assistant-a.example.test/oauth/client.json"
CLIENT_B = "https://assistant-b.example.test/oauth/client.json"
CALLBACK_A = "https://assistant-a.example.test/callback"
CALLBACK_B = "http://localhost:41375/callback"
PASSWORD = "disposable test password"
VERIFIER = "p" * 43


def authorization(client: str, redirect: str) -> dict[str, str]:
    return {
        "client_id": client,
        "redirect_uri": redirect,
        "resource": RESOURCE,
        "response_type": "code",
        "code_challenge": proof_challenge(VERIFIER),
        "code_challenge_method": "S256",
        "state": "fixture-state",
        "scope": " ".join(sorted(SCOPES)),
    }


def exchange(client: str, redirect: str, code: str) -> dict[str, str]:
    return {
        "grant_type": "authorization_code",
        "client_id": client,
        "redirect_uri": redirect,
        "resource": RESOURCE,
        "code": code,
        "code_verifier": VERIFIER,
    }


def test_two_users_can_connect_and_only_reach_their_linked_immich_account(tmp_path):
    async def run():
        repository = AccountRepository(tmp_path, ISSUER)
        database = SQLiteOAuth(tmp_path, ISSUER)
        users = LocalUsers(database)
        a = await users.add("fixture-a", PASSWORD)
        b = await users.add("fixture-b", PASSWORD + " b")
        assert database.credential(a.username).password_hash != PASSWORD

        first = Connection(
            uuid4(),
            "Disposable A",
            "immich.example.test",
            uuid4(),
            frozenset(),
            "4.0",
            True,
            1,
            uuid4(),
        )
        second = Connection(
            uuid4(),
            "Disposable B",
            "immich.example.test",
            uuid4(),
            frozenset(),
            "4.0",
            True,
            1,
            uuid4(),
        )
        repository.add_connection(first)
        repository.add_connection(second)
        link_a = repository.add_link(a.subject, CLIENT_A, first.id, frozenset({"metadata"}))
        repository.add_link(b.subject, CLIENT_B, second.id, frozenset())
        repository.add_link(a.subject, CLIENT_B, first.id, frozenset())
        with pytest.raises(Unavailable):
            repository.add_link(b.subject, CLIENT_A, first.id, frozenset())

        async def binding(subject, client_id):
            return await asyncio.to_thread(repository.binding, subject, client_id)

        async def fetch(client_id):
            callback = CALLBACK_A if client_id == CLIENT_A else "http://localhost/callback"
            methods = (
                {
                    "token_endpoint_auth_method": "private_key_jwt",
                    "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
                }
                if client_id == CLIENT_A
                else {"token_endpoint_auth_method": "none"}
            )
            return json.dumps(
                {"client_id": client_id, "redirect_uris": [callback], **methods}
            ).encode()

        def fixture_mcp(owner):
            async def handler(scope, receive, send):
                await JSONResponse({"owner": str(owner)})(scope, receive, send)

            return handler

        auth = OAuth(database, users, binding, RESOURCE, database.access_seconds)
        directory = ClientDirectory(frozenset({CLIENT_A, CLIENT_B}), {}, fetch)
        protected = linked_browse_app(
            ProtectedResource(
                RESOURCE, ISSUER, "photo.read", additional_scopes=SCOPES - {"photo.read"}
            ),
            local_verifier(ISSUER, auth, directory),
            {
                (a.subject, CLIENT_A): fixture_mcp(first.owner),
                (b.subject, CLIENT_B): fixture_mcp(second.owner),
                (a.subject, CLIENT_B): fixture_mcp(first.owner),
            },
        )
        app = standalone_oauth_app(ISSUER, auth, directory, protected)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ISSUER
        ) as client:
            initial = await client.post("/mcp")
            assert initial.status_code == 401
            assert (
                "/.well-known/oauth-protected-resource/mcp" in initial.headers["www-authenticate"]
            )
            metadata = (await client.get("/.well-known/oauth-protected-resource/mcp")).json()
            assert metadata["authorization_servers"] == [ISSUER]
            auth_metadata = (await client.get("/.well-known/oauth-authorization-server")).json()
            assert auth_metadata["client_id_metadata_document_supported"] is True
            assert auth_metadata["token_endpoint_auth_methods_supported"] == ["none"]
            assert "registration_endpoint" not in auth_metadata

            async def consent(fields, username, password):
                return await client.post(
                    "/oauth/authorize",
                    headers={"Origin": ISSUER},
                    data={
                        **fields,
                        "decision": "approve",
                        "username": username,
                        "password": password,
                    },
                )

            async def sign_in(fields, username, password):
                approved = await consent(fields, username, password)
                assert approved.status_code == 303
                values = parse_qs(urlsplit(approved.headers["location"]).query)
                assert values["iss"] == [ISSUER] and values["state"] == ["fixture-state"]
                return exchange(fields["client_id"], fields["redirect_uri"], values["code"][0])

            fields_a = authorization(CLIENT_A, CALLBACK_A)
            fields_b = authorization(CLIENT_B, CALLBACK_B)
            page = await client.get("/oauth/authorize", params=fields_b)
            assert page.status_code == 200 and "localhost" in page.text
            assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
            for bad in [
                fields_a | {"redirect_uri": CALLBACK_A + "/extra"},
                fields_a | {"code_challenge_method": "plain"},
                fields_a | {"resource": "https://elsewhere.example.test/mcp"},
                fields_b | {"redirect_uri": CALLBACK_B.replace("localhost", "127.0.0.1")},
            ]:
                rejected = await client.get("/oauth/authorize", params=bad)
                assert rejected.status_code == 400 and "location" not in rejected.headers
            cross_origin = await client.post("/oauth/authorize", data=fields_a)
            assert cross_origin.status_code == 400
            assert (await consent(fields_a, b.username, PASSWORD + " b")).status_code == 401

            grant_a = await sign_in(fields_a, a.username, PASSWORD)
            grant_b = await sign_in(fields_b, b.username, PASSWORD + " b")
            for bad in [
                grant_a | {"code_verifier": "q" * 43},
                grant_a | {"client_assertion": "fixture"},
                grant_a | {"client_id": CLIENT_B, "redirect_uri": CALLBACK_B},
                grant_a | {"resource": "https://elsewhere.example.test/mcp"},
            ]:
                assert (await client.post("/oauth/token", data=bad)).status_code == 400
            response_a = await client.post("/oauth/token", data=grant_a)
            response_b = await client.post("/oauth/token", data=grant_b)
            assert response_a.status_code == response_b.status_code == 200
            tokens_a, tokens_b = response_a.json(), response_b.json()
            assert set(tokens_a["scope"].split()) == {"photo.read", "photo.manage"}
            assert tokens_b["scope"] == "photo.read"

            async def mcp(tokens):
                return await client.post(
                    "/mcp", headers={"Authorization": "Bearer " + tokens["access_token"]}
                )

            assert (await mcp(tokens_a)).json()["owner"] == str(first.owner)
            assert (await mcp(tokens_b)).json()["owner"] == str(second.owner)

            refresh = {
                "grant_type": "refresh_token",
                "client_id": CLIENT_A,
                "refresh_token": tokens_a["refresh_token"],
            }
            assert (
                await client.post("/oauth/token", data=refresh | {"client_id": CLIENT_B})
            ).status_code == 400
            rotated = await client.post("/oauth/token", data=refresh)
            assert rotated.status_code == 200
            assert (await mcp(tokens_a)).status_code == 401
            assert (await mcp(rotated.json())).status_code == 200
            assert (await client.post("/oauth/token", data=refresh)).json() == {
                "error": "invalid_grant"
            }
            assert (await mcp(rotated.json())).status_code == 401
            assert (await client.post("/oauth/token", data=grant_a)).status_code == 400
            assert (await mcp(tokens_b)).status_code == 200

            replayed = await sign_in(fields_a, a.username, PASSWORD)
            replayed_tokens = (await client.post("/oauth/token", data=replayed)).json()
            assert (await mcp(replayed_tokens)).status_code == 200
            assert (await client.post("/oauth/token", data=replayed)).status_code == 400
            assert (await mcp(replayed_tokens)).status_code == 401

            grant_a = await sign_in(fields_a, a.username, PASSWORD)
            tokens_a = (await client.post("/oauth/token", data=grant_a)).json()
            assert (
                await client.post(
                    "/oauth/revoke",
                    data={"client_id": CLIENT_B, "token": tokens_a["refresh_token"]},
                )
            ).status_code == 200
            assert (await mcp(tokens_a)).status_code == 200
            assert (
                await client.post(
                    "/oauth/revoke",
                    data={"client_id": CLIENT_A, "token": tokens_a["refresh_token"]},
                )
            ).status_code == 200
            assert (await mcp(tokens_a)).status_code == 401

            tokens_a = (
                await client.post(
                    "/oauth/token", data=await sign_in(fields_a, a.username, PASSWORD)
                )
            ).json()
            repository.disable_link(link_a.id)
            assert (await mcp(tokens_a)).status_code == 401
            await users.disable(b.subject)
            assert (await mcp(tokens_b)).status_code == 401

    asyncio.run(asyncio.wait_for(run(), timeout=20))


def test_client_metadata_is_pinned_and_validated(monkeypatch):
    async def run():
        attempts = []
        addresses = ["93.184.216.34"]

        async def resolve(host, port, **kwargs):
            assert host == "assistant-a.example.test." and port == 443
            return [(None, None, None, None, (address, port)) for address in addresses]

        async def handle(_, request):
            assert request.url.host == addresses[0]
            assert (
                request.headers["host"]
                == request.extensions["sni_hostname"]
                == urlsplit(CLIENT_A).hostname
            )
            assert "authorization" not in request.headers
            attempts.append(request.url.path)
            return httpx.Response(302, headers={"Location": "https://another.example.test"})

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
        with pytest.raises(Unavailable):
            await read_document(CLIENT_A)
        addresses.append("127.0.0.1")
        with pytest.raises(Unavailable):
            await read_document(CLIENT_A)
        assert attempts == ["/oauth/client.json"]

        bad_documents = [
            {
                "client_id": CLIENT_A,
                "token_endpoint_auth_method": "none",
                "token_endpoint_auth_methods_supported": ["private_key_jwt"],
                "redirect_uris": [CALLBACK_A],
            },
            {
                "client_id": CLIENT_B,
                "token_endpoint_auth_method": "none",
                "redirect_uris": [CALLBACK_A],
            },
            {
                "client_id": CLIENT_A,
                "token_endpoint_auth_method": "client_secret_post",
                "redirect_uris": [CALLBACK_A],
            },
            {
                "client_id": CLIENT_A,
                "token_endpoint_auth_method": "none",
                "redirect_uris": ["http://other.example.test/"],
            },
        ]
        for document in bad_documents:

            async def fetch(_, document=document):
                return json.dumps(document).encode()

            directory = ClientDirectory(
                frozenset({CLIENT_A}), {"external-fixture": frozenset({CALLBACK_B})}, fetch
            )
            assert not await directory.redirects(CLIENT_A)
            assert not await directory.redirects(CLIENT_B)
            assert await directory.redirects("external-fixture") == frozenset({CALLBACK_B})

    asyncio.run(run())


def test_private_admin_provisions_users_without_disclosing_password_material(tmp_path):
    async def run():
        (tmp_path / "assets").mkdir()
        repository = AccountRepository(tmp_path, ISSUER)
        database = SQLiteOAuth(tmp_path, ISSUER)
        users = LocalUsers(database)
        # These collaborators are only used by Immich key operations.
        accounts = Accounts(repository, None, None)
        origin = "http://127.0.0.1:8767"
        credential = "private disposable operator password"
        app = admin_app(accounts, origin, credential, tmp_path, users=users)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin
        ) as client:
            payload = {"username": "fixture", "password": PASSWORD}
            assert (
                await client.post("/api/users", json=payload, headers={"Origin": origin})
            ).status_code == 401
            login = await client.post(
                "/api/session", json={"password": credential}, headers={"Origin": origin}
            )
            headers = {"Origin": origin, "X-CSRF-Token": login.json()["csrf"]}
            assert (await client.post("/api/users", json=payload)).status_code == 403
            created = await client.post("/api/users", json=payload, headers=headers)
            assert created.status_code == 201
            user = created.json()
            assert set(user) == {"subject", "username", "enabled"}
            state = await client.get("/api/accounts")
            assert state.json()["users"] == [user]
            assert PASSWORD not in state.text
            assert (
                await client.post(f"/api/users/{user['subject']}/disable", headers=headers)
            ).status_code == 200
            assert await users.authenticate("fixture", PASSWORD) is None

    asyncio.run(run())


def test_standalone_profile_requires_managed_accounts_and_excludes_external_issuer_fields():
    basic = f"""
resource = "{RESOURCE}"
issuer = "{ISSUER}"
tls_cert_file = "/isolation/cert.pem"
tls_key_file = "/isolation/key.pem"
"""
    standalone = f"""
[standalone]
cimd_clients = ["{CLIENT_A}"]
[managed]
admin_config = "/isolation/admin.toml"
workspace = "/isolation/workspace"
renderer_image = "sha256:{"0" * 64}"
"""
    parsed = RemoteSettings.parse((basic + standalone).encode())
    assert parsed.standalone.cimd_clients == frozenset({CLIENT_A})
    assert parsed.introspection_endpoint is None
    with pytest.raises(Unavailable):
        RemoteSettings.parse((basic + standalone.split("[managed]")[0]).encode())
    with pytest.raises(Unavailable):
        RemoteSettings.parse((basic + 'introspection_client_id = "legacy"\n' + standalone).encode())
