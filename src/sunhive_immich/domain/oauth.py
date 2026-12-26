"""Client registration and grant records for a single MCP resource."""

import base64
import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

PROOF = re.compile(r"[A-Za-z0-9_.~-]{43,128}")
CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")


def _valid_url(value: str, *, loopback: bool = False) -> bool:
    try:
        url = urlsplit(value)
        return bool(
            0 < len(value) <= 512
            and all(33 <= ord(char) <= 126 for char in value)
            and (
                url.scheme == "https"
                or (
                    loopback
                    and url.scheme == "http"
                    and url.hostname in {"localhost", "127.0.0.1", "::1"}
                )
            )
            and url.hostname
            and re.fullmatch(r"[a-zA-Z0-9.:\[\]-]+", url.netloc)
            and url.username is None
            and url.port != 0
            and "#" not in value
            and "\\" not in value
            and "%" not in url.netloc
        )
    except ValueError:
        return False


def https_url(value: str) -> bool:
    return _valid_url(value)


def redirect_url(value: str) -> bool:
    return _valid_url(value, loopback=True)


def registered_redirect(uri: str, choices: frozenset[str]) -> bool:
    if not redirect_url(uri):
        return False
    if uri in choices:
        return True
    target = urlsplit(uri)
    if target.scheme != "http":
        return False
    return any(
        urlsplit(registered)._replace(netloc=target.netloc) == target
        and urlsplit(registered).hostname == target.hostname
        for registered in choices
    )


def proof_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


@dataclass(frozen=True, slots=True)
class LocalUser:
    subject: str
    username: str
    enabled: bool


@dataclass(frozen=True, slots=True)
class UserCredential:
    user: LocalUser
    password_hash: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Authorization:
    client_id: str
    redirect_uri: str
    challenge: str
    scopes: frozenset[str]


@dataclass(frozen=True, slots=True)
class CodeProof:
    client_id: str
    redirect_uri: str
    challenge: str


@dataclass(frozen=True, slots=True)
class Grant:
    subject: str
    client_id: str
    binding: str
    scopes: frozenset[str]


@dataclass(frozen=True, slots=True)
class Tokens:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    scopes: frozenset[str]


class OAuthDenied(Exception):
    """A protocol refusal that is safe to send to the client."""

    def __init__(self, error: str) -> None:
        self.error = error
