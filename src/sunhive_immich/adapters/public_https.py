"""Credential-free, address-pinned GET for a previously admitted HTTPS URL."""

import asyncio
import ipaddress
import socket
import ssl

import httpx

from sunhive_immich.domain.photos import Unavailable


async def fetch_public_https(
    host: str, url: str, media_types: frozenset[str], limit: int, *, timeout: float = 12
) -> tuple[bytes, str]:
    try:
        async with asyncio.timeout(timeout):
            answers = await asyncio.get_running_loop().getaddrinfo(
                host + ".", 443, family=socket.AF_INET, type=socket.SOCK_STREAM
            )
            addresses = [ipaddress.IPv4Address(str(row[4][0])) for row in answers]
            if not addresses or any(
                not addr.is_global or addr.is_multicast or addr.is_reserved for addr in addresses
            ):
                raise Unavailable
            # Pin DNS while still authenticating the configured hostname with TLS.
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_default_certs()
            path = url[len("https://") + len(host) :]
            request = httpx.Request(
                "GET",
                f"https://{addresses[0]}{path}",
                headers={
                    "Host": host,
                    "Accept": ", ".join(sorted(media_types)),
                    "Accept-Encoding": "identity",
                },
                extensions={"sni_hostname": host},
            )
            # No client URL logging, inherited proxy, cookies, credentials or redirects.
            async with httpx.AsyncHTTPTransport(
                verify=context, trust_env=False, retries=0
            ) as transport:
                response = await transport.handle_async_request(request)
                try:
                    length = response.headers.get("content-length")
                    mime = response.headers.get("content-type", "").split(";")[0].lower()
                    if (
                        response.status_code != 200
                        or mime not in media_types
                        or response.headers.get("content-encoding", "identity") != "identity"
                        or (length is not None and not 0 < int(length) <= limit)
                    ):
                        raise Unavailable
                    payload = bytearray()
                    async for chunk in response.aiter_raw(chunk_size=65536):
                        if len(payload) + len(chunk) > limit:
                            raise Unavailable
                        payload.extend(chunk)
                    if not payload or (length is not None and int(length) != len(payload)):
                        raise Unavailable
                    return bytes(payload), mime
                finally:
                    await response.aclose()
    except (TimeoutError, httpx.HTTPError, OSError, ValueError):
        raise Unavailable from None
