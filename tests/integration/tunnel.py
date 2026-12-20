"""Disposable TLS tunnel. Both ends are fixed to IPv4 loopback on a hosted runner."""

import asyncio
import ssl
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from runner import require_blacksmith

from sunhive_immich.adapters.credentials import read_secret
from sunhive_immich.adapters.restricted import restricted_client
from sunhive_immich.bootstrap import verify_pilot_identity
from sunhive_immich.domain.photos import Unavailable


def certificate(root, name):
    cert = root / (name + ".crt")
    key = root / (name + ".key")
    subprocess.run(
        [
            "/usr/bin/openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=fixture",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        stderr=subprocess.DEVNULL,
    )
    return cert, key


async def relay(reader, writer):
    try:
        while chunk := await reader.read(65536):
            writer.write(chunk)
            await writer.drain()
    finally:
        writer.close()


@asynccontextmanager
async def fixture_tunnel(url, secret, expected_owner, *, admin=False):
    host = urlsplit(url)
    assert host.hostname == "127.0.0.1" and host.port
    require_blacksmith()

    async def proxy(reader, writer):
        upstream, sink = await asyncio.open_connection("127.0.0.1", host.port)
        await asyncio.gather(relay(reader, sink), relay(upstream, writer), return_exceptions=True)

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        secret_path = root / "fixture.key"
        secret_path.touch(mode=0o600)
        secret_path.write_text(secret)
        cert, key = certificate(root, "server")
        other, _ = certificate(root, "unrelated")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        async with await asyncio.start_server(proxy, "127.0.0.1", 0, ssl=ctx) as server:
            port = server.sockets[0].getsockname()[1]
            async with restricted_client(port, other, "test-only") as wrong:
                try:
                    await wrong.get("server/version")
                except httpx.ConnectError:
                    pass
                else:
                    raise AssertionError("unexpected trust root accepted")
            args = dict(port=port, ca_file=cert, key_file=secret_path)
            if not admin:
                await verify_pilot_identity(**args, expected_owner=expected_owner)
            try:
                await verify_pilot_identity(**args, expected_owner=UUID(int=1))
            except Unavailable:
                pass
            else:
                raise AssertionError("mismatched identity accepted")
            async with restricted_client(port, cert, read_secret(secret_path)) as identity:
                try:
                    await identity.post("search/metadata", json={})
                except Unavailable:
                    pass
                else:
                    raise AssertionError("preflight allowed a library query")
            async with restricted_client(
                port, cert, read_secret(secret_path), identity_only=False
            ) as client:
                response = await client.get("users/me")
                assert response.status_code == 200 and "x-api-key" not in response.request.headers
                try:
                    await client.get("shared-links")
                except Unavailable:
                    pass
                else:
                    raise AssertionError("unexpected route accepted")
                profile = root / "config.toml"
                profile.touch(mode=0o600)
                profile.write_text(
                    f'port={port}\nca_file="{cert}"\nowner="{expected_owner}"\nkey_file="{secret_path}"\n'
                )
                if admin:
                    async with pilot_session(profile) as session:
                        assert (await session.call_tool("auth_verify_identity", {})).isError
                    with profile.open("a") as config:
                        config.write("allow_admin=true\n")
                async with pilot_session(profile) as session:
                    assert {t.name for t in (await session.list_tools()).tools} == {
                        "auth_verify_identity",
                        "auth_whoami",
                    }
                    info = await session.call_tool("auth_whoami", {})
                    report = info.structuredContent
                    assert report["administrator"] is admin and report["pilot_eligible"]
                    assert (
                        report["permission_count"] == 4
                        and report["key_created_at"]
                        and report["key_updated_at"]
                    )
                    assert secret not in str(info) and str(expected_owner) not in str(info)
                    reply = await session.call_tool("auth_verify_identity", {})
                    assert not reply.isError and reply.structuredContent["media_access"] is False
                    assert reply.structuredContent["administrator"] is admin
                    assert secret not in str(reply) and str(expected_owner) not in str(reply)
                    assert (await session.call_tool("search_photos", {})).isError
                yield client, profile


@asynccontextmanager
async def pilot_session(profile, *, photos=False):
    args = ["-m", "sunhive_immich.bootstrap", "--profile", "pilot", "--config", str(profile)]
    if photos:
        args.append("--photos")
    params = StdioServerParameters(command=sys.executable, args=args)
    async with (
        asyncio.timeout(60),
        stdio_client(params) as streams,
        ClientSession(*streams) as session,
    ):
        await session.initialize()
        yield session
