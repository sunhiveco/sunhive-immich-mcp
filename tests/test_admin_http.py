import asyncio
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from starlette.responses import JSONResponse

from sunhive_immich.adapters.account_secrets import AccountSecrets
from sunhive_immich.adapters.admin_http import admin_app
from sunhive_immich.adapters.admin_profile import AdminSettings
from sunhive_immich.adapters.database.sqlite.accounts import AccountRepository
from sunhive_immich.adapters.remote_http import (
    ProtectedResource,
    VerifiedAccess,
    protected_resource_app,
)
from sunhive_immich.adapters.restricted import _BoundTransport, https_client
from sunhive_immich.application.accounts import Accounts
from sunhive_immich.bootstrap import configured_accounts, remote_check
from sunhive_immich.domain.accounts import AccountBinding, VerifiedAccount
from sunhive_immich.domain.photos import Unavailable

_ORIGIN = "https://admin.example.invalid"
_PASSWORD = "generated-local-operator-password"
_HOST = "photos.example.invalid"
_KEY = "generated-fixture-key"
_OWNER = uuid4()


def accounts_for(root: Path) -> Accounts:
    root.mkdir(mode=0o700)

    async def verify(host, key):
        assert host == _HOST and key.startswith("generated-")
        return VerifiedAccount(_OWNER, frozenset({"user.read"}), "4.0.0")

    return Accounts(AccountRepository(root), AccountSecrets(root), verify)


def test_configured_account_preflight_uses_only_identity_routes(tmp_path, monkeypatch):
    routes = []
    key_id = uuid4()
    grants = {"asset.read", "asset.view", "album.read", "user.read", "asset.update"}

    def fixture(request):
        routes.append(request.url.path)
        if request.url.path == "/api/server/version":
            assert "x-api-key" not in request.headers
            return httpx.Response(200, json={"major": 4, "minor": 0, "patch": 0})
        assert request.headers["x-api-key"] == _KEY
        if request.url.path == "/api/api-keys/me":
            return httpx.Response(200, json={"id": str(key_id), "permissions": sorted(grants)})
        assert request.url.path == "/api/users/me"
        return httpx.Response(200, json={"id": str(_OWNER), "isAdmin": False})

    def client(host, token):
        instance = https_client(host, token)
        transport = instance._transport
        assert isinstance(transport, _BoundTransport)
        transport._inner = httpx.MockTransport(fixture)
        return instance

    monkeypatch.setattr("sunhive_immich.bootstrap.https_client", client)
    tmp_path.chmod(0o700)
    accounts, _ = configured_accounts(
        AdminSettings(
            accounts_directory=tmp_path,
            issuer="https://issuer.example.invalid",
            password_file=tmp_path / "password",
            web_directory=tmp_path / "dist",
            allowed_hosts=frozenset({_HOST}),
        )
    )
    verified = asyncio.run(accounts.test_connection(_HOST, _KEY))
    assert verified == VerifiedAccount(_OWNER, frozenset(grants), "4.0.0")
    assert routes == ["/api/server/version", "/api/api-keys/me", "/api/users/me"]


def test_operator_setup_requires_origin_session_and_csrf(tmp_path):
    async def scenario():
        accounts = accounts_for(tmp_path / "accounts")
        dist = tmp_path / "web"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<html>Disposable test fixture</html>")
        application = admin_app(accounts, _ORIGIN, _PASSWORD, dist)
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url=_ORIGIN) as client:
            assert (await client.get("/")).status_code == 200
            assert (await client.get("/api/accounts")).status_code == 401
            assert (
                await client.post("/api/session", json={"password": _PASSWORD})
            ).status_code == 403
            response = await client.post(
                "/api/session", headers={"Origin": _ORIGIN}, json={"password": _PASSWORD}
            )
            assert response.status_code == 200
            assert all(
                flag in response.headers["set-cookie"]
                for flag in ("HttpOnly", "Secure", "SameSite=strict")
            )
            csrf = {"Origin": _ORIGIN, "X-CSRF-Token": response.json()["csrf"]}
            connection = {"label": "Generated photos", "host": f"https://{_HOST}", "key": _KEY}
            assert (
                await client.post(
                    "/api/connections/test", headers={"Origin": _ORIGIN}, json=connection
                )
            ).status_code == 403
            checked = await client.post(
                "/api/connections/test",
                headers=csrf,
                json={"host": connection["host"], "key": _KEY},
            )
            assert checked.json()["owner"] == str(_OWNER)
            assert (
                await client.post(
                    "/api/connections",
                    headers=csrf,
                    json=connection | {"expected_owner": str(uuid4())},
                )
            ).status_code == 400
            saved = await client.post(
                "/api/connections", headers=csrf, json=connection | {"expected_owner": str(_OWNER)}
            )
            assert (
                saved.status_code == 201
                and _KEY not in saved.text
                and "secret_id" not in saved.text
            )
            link = await client.post(
                "/api/links",
                headers=csrf,
                json={
                    "subject": "disposable-subject",
                    "client_id": "disposable-client",
                    "connection_id": saved.json()["id"],
                    "capabilities": ["albums"],
                },
            )
            assert link.status_code == 201
            disabled = await client.post(
                f"/api/links/{link.json()['id']}/disable", headers=csrf, json={}
            )
            assert disabled.status_code == 200
            report = await client.get("/api/accounts")
            assert report.json()["activity"][0]["action"] == "link_disabled"
            assert _KEY not in report.text and "secret_id" not in report.text
            assert (await client.delete("/api/session", headers=csrf)).status_code == 200
            assert (await client.get("/api/accounts")).status_code == 401
            assert (
                await client.get("https://different.example.invalid/api/session")
            ).status_code == 400

    asyncio.run(scenario())


def test_loaded_remote_binding_checks_scope_and_database_revocation(tmp_path):
    async def scenario():
        account_path = tmp_path / "accounts"
        accounts = accounts_for(account_path)
        saved = await accounts.add_connection("Generated", _HOST, _KEY, _OWNER)
        link = await accounts.add_link("subject", "client", saved.id, frozenset({"albums"}))
        guard = remote_check(frozenset({"photo.manage"}), accounts, AccountBinding(saved, link))
        target = "https://connector.example.invalid/mcp"
        issuer = "https://issuer.example.invalid"

        async def verify(token):
            scopes = {"photo.read"} | ({"photo.manage"} if token == "managed-fixture" else set())
            return VerifiedAccess(issuer, "subject", "client", target, frozenset(scopes))

        async def dispatch(_, scope, receive, send):
            try:
                await guard()
            except Unavailable:
                await JSONResponse({}, status_code=403)(scope, receive, send)
            else:
                await JSONResponse({}, status_code=200)(scope, receive, send)

        app = protected_resource_app(
            ProtectedResource(
                target, issuer, "photo.read", additional_scopes=frozenset({"photo.manage"})
            ),
            verify,
            dispatch,
        )
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            assert (
                await client.post(target, headers={"Authorization": "Bearer read-fixture"})
            ).status_code == 403
            headers = {"Authorization": "Bearer managed-fixture"}
            assert (await client.post(target, headers=headers)).status_code == 200
            repository = AccountRepository(account_path)
            await asyncio.to_thread(repository.disable_link, link.id)
            assert (await client.post(target, headers=headers)).status_code == 403
        with pytest.raises(Unavailable):
            await guard()

    asyncio.run(scenario())


def test_https_admin_prefix_scopes_sign_in_and_session_to_admin_routes(tmp_path):
    async def scenario():
        origin = "https://mcp.example.invalid"
        accounts = accounts_for(tmp_path / "accounts")
        dist = tmp_path / "web"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text('<script src="./assets/fixture.js"></script>')
        (dist / "assets" / "fixture.js").write_text("export {};")
        app = admin_app(accounts, origin, _PASSWORD, dist, path_prefix="/admin")

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin
        ) as client:
            redirect = await client.get("/admin")
            assert redirect.status_code == 308 and redirect.headers["location"] == "/admin/"
            assert (await client.get("/admin/")).status_code == 200
            assert (await client.get("/admin/assets/fixture.js")).status_code == 200
            assert (await client.get("/api/session")).status_code == 404
            assert (await client.get("/admin/api/accounts")).status_code == 401

            session = await client.post(
                "/admin/api/session", json={"password": _PASSWORD}, headers={"Origin": origin}
            )
            assert session.status_code == 200
            assert all(
                flag in session.headers["set-cookie"]
                for flag in (
                    "__Secure-sunhive_admin=",
                    "Secure",
                    "HttpOnly",
                    "SameSite=strict",
                    "Path=/admin/",
                )
            )
            assert "cookie" not in client.build_request("POST", "/mcp").headers
            assert "cookie" not in client.build_request("GET", "/oauth/authorize").headers
            assert (await client.get("/admin/api/accounts")).status_code == 200
            forged = await client.delete(
                "/admin/api/session",
                headers={
                    "Origin": "https://other.example.invalid",
                    "X-CSRF-Token": session.json()["csrf"],
                },
            )
            assert forged.status_code == 403
            unsigned = await client.delete("/admin/api/session", headers={"Origin": origin})
            assert unsigned.status_code == 403
            signed = await client.delete(
                "/admin/api/session",
                headers={"Origin": origin, "X-CSRF-Token": session.json()["csrf"]},
            )
            assert signed.status_code == 200
            assert "Path=/admin/" in signed.headers["set-cookie"]
            assert (await client.get("/admin/api/accounts")).status_code == 401

    asyncio.run(scenario())
