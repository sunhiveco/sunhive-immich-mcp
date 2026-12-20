import asyncio
import sys
from uuid import UUID

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from sunhive_immich import bootstrap
from sunhive_immich.adapters.profile import Profile
from sunhive_immich.adapters.restricted import https_client
from sunhive_immich.domain.photos import Unavailable

FIXTURE_VALUE = "synthetic-token"
BASE = f'host="photos.example.invalid"\nowner="{UUID(int=1)}"\nkey_file="/private/key"\n'


@pytest.mark.parametrize(
    "host",
    [
        "http://example.invalid",
        "example.invalid:443",
        "a.b/path",
        "a.b@c.d",
        "127.0.0.1",
        "x.y?z",
        "a.b#c",
        "a..b",
    ],
)
def test_direct_target_is_only_a_hostname(host):
    with pytest.raises(Unavailable):
        https_client(host, "synthetic")


@pytest.mark.parametrize("extra", ["port=1234", 'key="value"', "[photos]\napproved=[]"])
def test_invalid_profile(extra):
    with pytest.raises(Unavailable):
        Profile.parse((BASE + extra).encode())


@pytest.mark.parametrize(
    "args", [["--http", "--profile", "pilot"], ["--photos"], ["--config", "/nonexistent/invalid"]]
)
def test_no_accidental_profile(monkeypatch, args):
    monkeypatch.setattr(sys, "argv", ["mcp", *args])
    with pytest.raises(SystemExit) as stop:
        bootstrap.main()
    assert stop.value.code == 2


@pytest.mark.parametrize("setting,allowed", [("", False), ("false", False), ("true", True)])
def test_identity_only_stdio_role_and_account(monkeypatch, tmp_path, setting, allowed, capsys):
    import httpx

    from sunhive_immich.adapters.demo import OWNER, Demo

    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    path = root / "config.toml"
    secret = root / "key"
    secret.write_text(FIXTURE_VALUE)
    path.write_text(BASE.replace("/private/key", str(secret)).replace(str(UUID(int=1)), str(OWNER)))
    if setting:
        path.write_text(path.read_text() + f"allow_admin={setting}\n")
    for p in [path, secret]:
        p.chmod(0o600)
    demo = Demo()
    calls = []
    admin = True
    user = OWNER

    def handle(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/users/me"):
            return httpx.Response(200, json={"id": str(user), "isAdmin": admin})
        return demo(request)

    def connect(host, token, *, identity_only):
        assert host == "photos.example.invalid" and token == FIXTURE_VALUE and identity_only
        return httpx.AsyncClient(
            transport=httpx.MockTransport(handle), base_url="https://demo.invalid/api/"
        )

    async def test_server(self):
        nonlocal user, admin
        async with create_connected_server_and_client_session(self) as session:
            assert {t.name for t in (await session.list_tools()).tools} == {
                "auth_verify_identity",
                "auth_whoami",
            }
            report = (await session.call_tool("auth_whoami", {})).structuredContent
            assert report["pilot_eligible"] is allowed
            assert report["administrator"] and report["expected_account"]
            first = await session.call_tool("auth_verify_identity", {})
            assert first.isError is (not allowed)
            if allowed:
                assert first.structuredContent["administrator"] is True
                assert first.structuredContent["media_access"] is False
            user = UUID(int=7)
            assert (await session.call_tool("auth_verify_identity", {})).isError
            user = OWNER
            admin = False
            verified = await session.call_tool("auth_verify_identity", {})
            assert not verified.isError
            assert verified.structuredContent["administrator"] is False
            assert FIXTURE_VALUE not in str(verified)
            assert calls == ["/api/server/version", "/api/api-keys/me", "/api/users/me"] * 4

    monkeypatch.setattr(bootstrap, "https_client", connect)
    monkeypatch.setattr(
        "sunhive_immich.adapters.mcp_server.RedactedMCP.run_stdio_async", test_server
    )
    asyncio.run(bootstrap.pilot(path))
    assert ("administrator accounts permitted" in capsys.readouterr().err) is allowed
    with pytest.raises(Unavailable):
        asyncio.run(bootstrap.pilot(path, photos=True))


@pytest.mark.parametrize("value", ['"true"', "1", '"yes"'])
def test_admin_requires_literal_boolean(value):
    with pytest.raises(Unavailable):
        Profile.parse((BASE + "allow_admin=" + value).encode())


def test_whoami_reports_scope_changes_without_granting_access():
    import httpx

    from sunhive_immich.adapters.demo import OWNER, Demo
    from sunhive_immich.adapters.immich import PILOT, Immich
    from sunhive_immich.adapters.mcp_server import identity_server

    demo = Demo()
    scopes = [*PILOT, "asset.delete", "asset.download"]
    user_calls = 0

    def handle(request):
        nonlocal user_calls
        if request.url.path == "/api/api-keys/me":
            return httpx.Response(
                200,
                json={"name": "private-label", "secret": FIXTURE_VALUE, "permissions": scopes},
            )
        if request.url.path == "/api/users/me":
            user_calls += 1
            return httpx.Response(
                200, json={"id": str(OWNER), "isAdmin": False, "email": "private@example.invalid"}
            )
        assert request.url.path == "/api/server/version"
        return demo(request)

    async def scenario():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handle), base_url="https://demo.invalid/api/"
        ) as client:
            library = Immich(client)

            async def verify():
                await library.principal()
                return {"verified": True}

            app = identity_server(verify, lambda: library.auth_whoami(OWNER))
            async with create_connected_server_and_client_session(app) as session:
                reply = await session.call_tool("auth_whoami", {})
                for value in (
                    "private-label",
                    FIXTURE_VALUE,
                    str(OWNER),
                    "private@example.invalid",
                ):
                    assert value not in str(reply)
                report = reply.structuredContent
                assert report["permissions"] == sorted(scopes)
                assert report["extra_permissions"] == ["asset.delete", "asset.download"]
                assert not report["pilot_eligible"] and not report["media_access"]
                assert (await session.call_tool("auth_verify_identity", {})).isError
                scopes[:] = ["asset.view"]
                report = (await session.call_tool("auth_whoami", {})).structuredContent
                assert report["missing_permissions"] == sorted(PILOT - {"asset.view"})
                assert report["administrator"] is None and report["expected_account"] is None
                assert user_calls == 1
                scopes[:] = ["all"]
                report = (await session.call_tool("auth_whoami", {})).structuredContent
                assert report["all_permissions"] and not report["missing_permissions"]
                assert not report["pilot_eligible"]
                scopes[:] = list(PILOT)
                assert not (await library.auth_whoami(UUID(int=7)))["pilot_eligible"]
                assert (await session.call_tool("auth_whoami", {})).structuredContent[
                    "pilot_eligible"
                ]
                scopes[:] = [FIXTURE_VALUE]
                assert (await session.call_tool("auth_whoami", {})).isError

    asyncio.run(scenario())


def test_offline_profile_review_never_opens_keys(tmp_path):
    paths = [tmp_path / "one", tmp_path / "two"]
    for i, path in enumerate(paths):
        path.write_text(
            BASE.replace("photos.", f"photos{i}.").replace("/private/key", f"/private/key{i}")
        )
        path.chmod(0o600)
    reports = bootstrap.offline_profiles(paths)
    assert len(reports) == 2 and not any(r["online_verified"] for r in reports)
    assert "photos0" not in str(reports) and "private" not in str(reports)
    with pytest.raises(Unavailable):
        bootstrap.offline_profiles([paths[0], paths[0]])
    paths[1].write_text(BASE + 'allowed_tools=["unknown"]')
    with pytest.raises(Unavailable):
        bootstrap.offline_profiles(paths)


@pytest.mark.parametrize(
    "args",
    [
        ["--profile", "pilot", "--workbench"],
        ["--workbench", "--http"],
        ["--archive-dir", "/nonexistent"],
        ["--check-profiles", "/nonexistent", "--workbench"],
    ],
)
def test_workbench_isolation(monkeypatch, args):
    monkeypatch.setattr(sys, "argv", ["mcp", *args])
    with pytest.raises(SystemExit) as stop:
        bootstrap.main()
    assert stop.value.code == 2
