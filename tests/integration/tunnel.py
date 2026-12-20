"""Disposable TLS tunnel. Both ends are fixed to IPv4 loopback on a hosted runner."""

import asyncio
import os
import ssl
import subprocess
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from sunhive_immich.adapters.credentials import read_secret
from sunhive_immich.adapters.restricted import restricted_client
from sunhive_immich.bootstrap import verify_pilot_identity
from sunhive_immich.domain.photos import Unavailable


def certificate(root, name):
    cert = root / (name + ".crt")
    key = root / (name + ".key")
    subprocess.run(
        [
            "openssl",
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
async def fixture_tunnel(url, secret, expected_owner):
    host = urlsplit(url)
    assert host.hostname == "127.0.0.1" and host.port
    assert os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"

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
                yield client
