import asyncio
import io
from uuid import uuid4

import httpx
import pytest
from PIL import Image

from sunhive_immich.adapters.url_import import HostAttachments
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable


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


def test_signed_image_fetch_checks_tls_destination_type_and_size(monkeypatch):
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
        url = "https://files.example.test/attachments/edit?signature=fixture%2F%2B"
        assert await fetch(actor, "file-001", url) == raw
        mime = "image/jpeg"
        with pytest.raises(Unavailable):
            await fetch(actor, "file-001", url)
        mime, status = "image/png", 302
        with pytest.raises(Unavailable):
            await fetch(actor, "file-001", url)
        assert calls == [b"signature=fixture%2F%2B"] * 3

    asyncio.run(flow())
