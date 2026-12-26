"""Verify accounts, manage immutable secret references and gate loaded OAuth bindings."""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

from sunhive_immich.domain.accounts import (
    MANAGED_CAPABILITIES,
    AccountBinding,
    AccountLink,
    AccountSnapshot,
    Connection,
    VerifiedAccount,
)
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.ports.accounts import AccountsRepository, SecretStore

Verifier = Callable[[str, str], Awaitable[VerifiedAccount]]


def _text(value: str, limit: int) -> None:
    if not 1 <= len(value) <= limit or value.strip() != value or not value.isprintable():
        raise Unavailable


class Accounts:
    def __init__(
        self, repository: AccountsRepository, secrets: SecretStore, verify: Verifier
    ) -> None:
        self._repository = repository
        self._secrets = secrets
        self._verify = verify

    async def snapshot(self) -> AccountSnapshot:
        return await asyncio.to_thread(self._repository.snapshot)

    async def test_connection(self, host: str, key: str) -> VerifiedAccount:
        _text(host, 253)
        if not 1 <= len(key) <= 4096 or any(not 33 <= ord(char) <= 126 for char in key):
            raise Unavailable
        try:
            async with asyncio.timeout(15):
                verified = await self._verify(host, key)
        except (OSError, TimeoutError):
            raise Unavailable from None
        if (
            not verified.owner.int
            or verified.is_admin
            or not verified.permissions
            or {"all", "*"} & verified.permissions
        ):
            raise Unavailable
        return verified

    async def add_connection(
        self, label: str, host: str, key: str, expected_owner: UUID
    ) -> Connection:
        _text(label, 80)
        verified = await self.test_connection(host, key)
        if verified.owner != expected_owner:
            raise Unavailable
        connection = Connection(
            uuid4(),
            label,
            host,
            verified.owner,
            verified.permissions,
            verified.version,
            True,
            1,
            uuid4(),
        )
        await asyncio.to_thread(self._save_connection, connection, key)
        return connection

    def _save_connection(self, connection: Connection, key: str) -> None:
        self._secrets.create(connection.secret_id, key)
        try:
            self._repository.add_connection(connection)
        except Unavailable:
            self._discard_unreferenced(connection.secret_id)
            raise

    async def rotate_key(self, uid: UUID, key: str) -> Connection:
        prior = await asyncio.to_thread(self._repository.connection, uid)
        if not prior.enabled:
            raise Unavailable
        verified = await self.test_connection(prior.host, key)
        if verified.owner != prior.owner:
            raise Unavailable
        return await asyncio.to_thread(self._save_rotation, prior, verified, key)

    def _save_rotation(self, prior: Connection, verified: VerifiedAccount, key: str) -> Connection:
        secret = uuid4()
        self._secrets.create(secret, key)
        try:
            return self._repository.rotate_key(prior, verified, secret)
        except Unavailable:
            self._discard_unreferenced(secret)
            raise

    def _discard_unreferenced(self, secret: UUID) -> None:
        # Verify the durable outcome before removing a key after a failed SQL operation.
        if not self._repository.references_secret(secret):
            self._secrets.discard(secret)

    async def disable_connection(self, uid: UUID) -> None:
        await asyncio.to_thread(self._repository.disable_connection, uid)

    async def add_link(
        self, subject: str, client_id: str, connection_id: UUID, capabilities: frozenset[str]
    ) -> AccountLink:
        _text(subject, 512)
        _text(client_id, 512)
        if not capabilities <= MANAGED_CAPABILITIES:
            raise Unavailable
        return await asyncio.to_thread(
            self._repository.add_link, subject, client_id, connection_id, capabilities
        )

    async def disable_link(self, uid: UUID) -> None:
        await asyncio.to_thread(self._repository.disable_link, uid)

    async def binding(self, subject: str, client_id: str) -> AccountBinding | None:
        return await asyncio.to_thread(self._repository.binding, subject, client_id)

    async def require_binding(self, binding: AccountBinding) -> None:
        await asyncio.to_thread(self._repository.require_binding, binding)

    async def key(self, connection: Connection) -> str:
        return await asyncio.to_thread(self._read_key, connection)

    def _read_key(self, connection: Connection) -> str:
        if not connection.enabled or self._repository.connection(connection.id) != connection:
            raise Unavailable
        return self._secrets.read(connection.secret_id)
