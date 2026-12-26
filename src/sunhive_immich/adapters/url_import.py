"""Credential-free JPEG retrieval from explicitly configured public HTTPS origins."""

import re
from urllib.parse import urlsplit

from sunhive_immich.adapters.public_https import fetch_public_https
from sunhive_immich.adapters.restricted import validate_host
from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import Media, identify_original

_SEGMENTS = re.compile(r"[A-Za-z0-9._~/-]+")
_ATTACHMENT_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})


def _safe_segments(path: str) -> bool:
    return bool(_SEGMENTS.fullmatch(path)) and all(
        part not in ("", ".", "..") for part in path.split("/")
    )


class HttpsImport:
    def __init__(self, hosts: frozenset[str]):
        if not isinstance(hosts, frozenset) or not 1 <= len(hosts) <= 8:
            raise Unavailable
        for name in hosts:
            validate_host(name)
        self._hosts = hosts

    def host(self, url: str) -> str:
        """Pure validation only. Never resolve or contact a host before approval."""
        if type(url) is not str or len(url) > 1024:
            raise Unavailable
        match = re.fullmatch(r"https://([a-z0-9.-]+)/([A-Za-z0-9._~/-]+)", url)
        if not match or match[1] not in self._hosts or not _safe_segments(match[2]):
            raise Unavailable
        return match[1]

    async def fetch(self, url: str) -> bytes:
        host = self.host(url)
        data, _ = await fetch_public_https(host, url, frozenset({"image/jpeg"}), PREVIEW_BYTES)
        if not data.startswith(b"\xff\xd8"):
            raise Unavailable
        return data


class HostAttachments:
    """Fetch a short-lived client attachment from one operator-approved file service."""

    def __init__(self, host: str, prefix: str) -> None:
        validate_host(host)
        if (
            not prefix.startswith("/")
            or not prefix.endswith("/")
            or not _safe_segments(prefix[1:-1])
        ):
            raise Unavailable
        self._host = host
        self._prefix = prefix

    def validate_url(self, url: str) -> None:
        if (
            type(url) is not str
            or not url.isascii()
            or not 1 <= len(url) <= 4096
            or any(ord(char) <= 32 or ord(char) == 127 for char in url)
            or "\\" in url
            or "#" in url
        ):
            raise Unavailable
        try:
            parts = urlsplit(url)
        except ValueError:
            raise Unavailable from None
        if (
            parts.scheme != "https"
            or parts.netloc != self._host
            or not parts.path.startswith(self._prefix)
            or not _safe_segments(parts.path[1:])
            or not parts.query
        ):
            raise Unavailable

    async def __call__(self, actor: Actor, file_id: str, url: str) -> bytes:
        if (
            not actor.owner.int
            or not actor.session.int
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", file_id)
        ):
            raise Unavailable
        self.validate_url(url)
        data, content_type = await fetch_public_https(self._host, url, _ATTACHMENT_TYPES, 4_000_000)
        media = identify_original(data)
        if media not in (Media.JPEG, Media.PNG, Media.WEBP) or content_type != media.mime:
            raise Unavailable
        return data
