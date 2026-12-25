import asyncio
import io
from uuid import uuid4

import httpx
import pytest
from PIL import Image

from sunhive_immich.adapters.url_import import HostAttachments
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable


@pytest.fixture
def attachment_url():
    return "https://files.example.test/attachments/edit?signature=fixture%2F%2B"


@pytest.mark.parametrize(
    "url",
    [
        "http://files.example.test/attachments/edit?signature=fixture",
        "https://files.example.test.evil/attachments/edit?signature=fixture",
        "https://files.example.test@evil.test/attachments/edit?signature=fixture",
        "https://files.example.test:443/attachments/edit?signature=fixture",
        "https://files.example.test/other/edit?signature=fixture",
        "https://files.example.test/attachments/../edit?signature=fixture",
        "https://files.example.test/attachments/%2e%2e/edit?signature=fixture",
        "https://files.example.test/attachments/edit",
        "https://files.example.test/attachments/edit?signature=fixture#fragment",
    ],
)
def test_host_attachment_origin_and_path_are_pinned(url):
    with pytest.raises(Unavailable):
        HostAttachments("files.example.test", "/attachments/").validate_url(url)


def test_signed_image_fetch_checks_tls_destination_and_type(monkeypatch, attachment_url):
    with io.BytesIO() as encoded:
        Image.new("RGB", (6, 8), "blue").save(encoded, format="PNG")
        raw = encoded.getvalue()

    async def flow():
        status, mime = 200, "image/png"
        calls = []

        async def resolve(host, port, **kwargs):
            assert host == "files.example.test." and port == 443
            return [(None, None, None, None, ("8.8.8.8", 443))]

        async def handle(transport, request):
            calls.append(request.url.query)
            assert request.url.host == "8.8.8.8"
            assert (
                request.headers["Host"]
                == request.extensions["sni_hostname"]
                == "files.example.test"
            )
            assert not {"authorization", "x-api-key", "cookie"} & set(request.headers)
            return httpx.Response(
                status,
                headers={"Content-Type": mime, "Location": "https://outside.example.test/"},
                stream=httpx.ByteStream(raw),
            )

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
        fetch = HostAttachments("files.example.test", "/attachments/")
        actor = Actor(uuid4(), uuid4())
        assert await fetch(actor, "file-001", attachment_url) == raw
        mime = "image/jpeg"
        with pytest.raises(Unavailable):
            await fetch(actor, "file-001", attachment_url)
        mime, status = "image/png", 302
        with pytest.raises(Unavailable):
            await fetch(actor, "file-001", attachment_url)
        assert calls == [b"signature=fixture%2F%2B"] * 3

    asyncio.run(flow())


@pytest.mark.parametrize("status", [403, 410])
def test_expired_attachment_is_closed_without_reading(status, monkeypatch, attachment_url):
    class NoPayload(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            pytest.fail("The file service denied access before returning an image.")
            yield b""

        async def aclose(self):
            self.closed = True

    async def flow():
        stream = NoPayload()

        async def resolve(*args, **kwargs):
            return [(None, None, None, None, ("8.8.8.8", 443))]

        async def handle(transport, request):
            return httpx.Response(status, headers={"Content-Type": "image/png"}, stream=stream)

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
        with pytest.raises(Unavailable):
            await HostAttachments("files.example.test", "/attachments/")(
                Actor(uuid4(), uuid4()), "file-001", attachment_url
            )
        assert stream.closed

    asyncio.run(flow())


def test_attachment_rejects_a_disallowed_dns_answer_before_connecting(monkeypatch, attachment_url):
    async def flow():
        async def resolve(*args, **kwargs):
            return [
                (None, None, None, None, ("8.8.8.8", 443)),
                (None, None, None, None, ("192.168.1.24", 443)),
            ]

        async def connect(transport, request):
            pytest.fail("A host with a nonpublic DNS result must be rejected before connecting.")

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", connect)
        with pytest.raises(Unavailable):
            await HostAttachments("files.example.test", "/attachments/")(
                Actor(uuid4(), uuid4()), "file-001", attachment_url
            )

    asyncio.run(flow())
