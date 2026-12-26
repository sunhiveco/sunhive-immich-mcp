"""Local user authentication, consent policy and resource-bound OAuth grants."""

import asyncio
import hashlib
import re
import secrets
from collections import deque
from collections.abc import Awaitable, Callable
from hmac import compare_digest
from time import monotonic, time
from uuid import uuid4

from sunhive_immich.domain.accounts import AccountBinding
from sunhive_immich.domain.oauth import (
    PROOF,
    Authorization,
    CodeProof,
    Grant,
    LocalUser,
    OAuthDenied,
    Tokens,
    UserCredential,
    proof_challenge,
)
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.ports.oauth import OAuthRepository

READ_SCOPE = "photo.read"
EDIT_SCOPES = frozenset({"photo.edit", "photo.publish"})
MANAGE_SCOPE = frozenset({"photo.manage"})
SCOPES = frozenset({READ_SCOPE}) | EDIT_SCOPES | MANAGE_SCOPE

Binding = Callable[[str, str], Awaitable[AccountBinding | None]]
_USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,63}")


def _password(password: str, salt: bytes) -> str:
    key = hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024 * 1024)
    return salt.hex() + ":" + key.hex()


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _binding_id(binding: AccountBinding) -> str:
    return (
        f"{binding.link.id}:{binding.link.revision}:"
        f"{binding.connection.id}:{binding.connection.revision}"
    )


class LocalUsers:
    def __init__(self, repository: OAuthRepository) -> None:
        self._repository = repository
        self._attempts: deque[float] = deque(maxlen=20)
        self._slots = asyncio.Semaphore(2)
        self._dummy_salt = secrets.token_bytes(16)

    async def list(self) -> tuple[LocalUser, ...]:
        return await asyncio.to_thread(self._repository.users)

    async def add(self, username: str, password: str) -> LocalUser:
        if not _USERNAME.fullmatch(username) or not 16 <= len(password) <= 256:
            raise Unavailable
        encoded = await self._hash(password, secrets.token_bytes(16))
        user = LocalUser(str(uuid4()), username, True)
        await asyncio.to_thread(self._repository.add_user, UserCredential(user, encoded))
        return user

    async def disable(self, subject: str) -> None:
        await asyncio.to_thread(self._repository.disable_user, subject)

    async def _hash(self, password: str, salt: bytes) -> str:
        async with self._slots:
            return await asyncio.to_thread(_password, password, salt)

    async def authenticate(self, username: str, password: str) -> LocalUser | None:
        now = monotonic()
        while self._attempts and self._attempts[0] <= now - 60:
            self._attempts.popleft()
        if len(self._attempts) == self._attempts.maxlen:
            raise OAuthDenied("temporarily_unavailable")
        self._attempts.append(now)
        if not _USERNAME.fullmatch(username) or not 1 <= len(password) <= 256:
            return None
        credential = await asyncio.to_thread(self._repository.credential, username)
        salt = (
            bytes.fromhex(credential.password_hash.partition(":")[0])
            if credential is not None
            else self._dummy_salt
        )
        entered = await self._hash(password, salt)
        if (
            credential is not None
            and compare_digest(entered, credential.password_hash)
            and credential.user.enabled
        ):
            return credential.user
        return None


class OAuth:
    def __init__(
        self,
        repository: OAuthRepository,
        users: LocalUsers,
        binding: Binding,
        resource: str,
        access_seconds: int,
        *,
        clock: Callable[[], float] = time,
    ) -> None:
        self._repository = repository
        self.users = users
        self._binding = binding
        self.resource = resource
        self.access_seconds = access_seconds
        self._clock = clock

    async def authorize(self, request: Authorization, username: str, password: str) -> str:
        user = await self.users.authenticate(username, password)
        binding = await self._binding(user.subject, request.client_id) if user else None
        if binding is None or user is None:
            raise OAuthDenied("access_denied")
        allowed = {READ_SCOPE}
        if "edit" in binding.link.capabilities:
            allowed |= EDIT_SCOPES
        if binding.link.capabilities - {"edit"}:
            allowed |= MANAGE_SCOPE
        allowed_scopes = frozenset(allowed & (request.scopes or SCOPES))
        if READ_SCOPE not in allowed_scopes:
            raise OAuthDenied("invalid_scope")
        grant = Grant(user.subject, request.client_id, _binding_id(binding), allowed_scopes)
        code = secrets.token_urlsafe(32)
        now = int(self._clock())
        await asyncio.to_thread(
            self._repository.save_code, _digest(code), request, grant, now, now + 90
        )
        return code

    async def _active(self, grant: Grant) -> bool:
        binding = await self._binding(grant.subject, grant.client_id)
        return binding is not None and _binding_id(binding) == grant.binding

    async def issue(
        self,
        client_id: str,
        secret: str,
        *,
        redirect: str | None = None,
        verifier: str = "",
    ) -> Tokens:
        if not PROOF.fullmatch(secret):
            raise OAuthDenied("invalid_grant")
        now = int(self._clock())
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        if redirect is None:
            grant = await asyncio.to_thread(
                self._repository.refresh,
                client_id,
                _digest(secret),
                _digest(access),
                _digest(refresh),
                now,
            )
        else:
            if not PROOF.fullmatch(verifier):
                raise OAuthDenied("invalid_grant")
            proof = CodeProof(client_id, redirect, proof_challenge(verifier))
            grant = await asyncio.to_thread(
                self._repository.exchange,
                _digest(secret),
                proof,
                _digest(access),
                _digest(refresh),
                now,
            )
        if grant is None or not await self._active(grant):
            if grant is not None:
                await self.revoke(client_id, refresh)
            raise OAuthDenied("invalid_grant")
        return Tokens(access, refresh, grant.scopes)

    async def verify(self, token: str) -> Grant | None:
        if not PROOF.fullmatch(token):
            return None
        grant = await asyncio.to_thread(self._repository.verify, _digest(token), int(self._clock()))
        return grant if grant is not None and await self._active(grant) else None

    async def revoke(self, client_id: str, token: str) -> None:
        if PROOF.fullmatch(token):
            await asyncio.to_thread(self._repository.revoke, client_id, _digest(token))
