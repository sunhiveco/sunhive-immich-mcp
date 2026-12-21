"""Credential-free JPEG retrieval from explicitly configured public HTTPS origins."""

import asyncio
import ipaddress
import re
import socket
import ssl

import httpx

from sunhive_immich.adapters.restricted import validate_host
from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.photos import Unavailable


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
        if (
            not match
            or match[1] not in self._hosts
            or any(part in ("", ".", "..") for part in match[2].split("/"))
        ):
            raise Unavailable
        return match[1]

    async def fetch(self, url: str) -> bytes:
        host = self.host(url)
        try:
            async with asyncio.timeout(12):
                answers = await asyncio.get_running_loop().getaddrinfo(
                    host + ".", 443, family=socket.AF_INET, type=socket.SOCK_STREAM
                )
                addresses = [ipaddress.IPv4Address(str(row[4][0])) for row in answers]
                if not addresses or any(
                    not addr.is_global or addr.is_multicast or addr.is_reserved
                    for addr in addresses
                ):
                    raise Unavailable
                # The numeric target cannot be rebound between validation and connect.
                # SNI and certificate checks still authenticate the approved hostname.
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                context.minimum_version = ssl.TLSVersion.TLSv1_2
                context.load_default_certs()
                path = url[len("https://") + len(host) :]
                request = httpx.Request(
                    "GET",
                    f"https://{addresses[0]}{path}",
                    headers={"Host": host, "Accept": "image/jpeg", "Accept-Encoding": "identity"},
                    extensions={"sni_hostname": host},
                )
                # Bypass client-level URL logging, proxy discovery, cookies and redirects.
                async with httpx.AsyncHTTPTransport(
                    verify=context, trust_env=False, retries=0
                ) as transport:
                    response = await transport.handle_async_request(request)
                    try:
                        length = response.headers.get("content-length")
                        if (
                            response.status_code != 200
                            or response.headers.get("content-type", "").split(";")[0].lower()
                            != "image/jpeg"
                            or response.headers.get("content-encoding", "identity") != "identity"
                            or (length is not None and not 0 < int(length) <= PREVIEW_BYTES)
                        ):
                            raise Unavailable
                        buf = bytearray()
                        async for chunk in response.aiter_raw(chunk_size=65536):
                            if len(buf) + len(chunk) > PREVIEW_BYTES:
                                raise Unavailable
                            buf.extend(chunk)
                        if not buf.startswith(b"\xff\xd8") or (
                            length is not None and int(length) != len(buf)
                        ):
                            raise Unavailable
                        return bytes(buf)
                    finally:
                        await response.aclose()
        except (httpx.HTTPError, OSError, ValueError):
            raise Unavailable from None
