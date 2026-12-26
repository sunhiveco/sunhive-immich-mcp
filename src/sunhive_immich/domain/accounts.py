"""Account configuration and versioned OAuth bindings."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

MANAGED_CAPABILITIES = frozenset({"edit", "albums", "assets", "metadata"})
MAX_REMOTE_PRINCIPALS = 8


@dataclass(frozen=True, slots=True)
class VerifiedAccount:
    owner: UUID
    permissions: frozenset[str]
    version: str
    is_admin: bool = False


@dataclass(frozen=True, slots=True)
class Connection:
    id: UUID
    label: str
    host: str
    owner: UUID
    permissions: frozenset[str]
    version: str
    enabled: bool
    revision: int
    secret_id: UUID = field(repr=False)


@dataclass(frozen=True, slots=True)
class AccountLink:
    id: UUID
    subject: str
    client_id: str
    connection_id: UUID
    capabilities: frozenset[str]
    enabled: bool
    revision: int


@dataclass(frozen=True, slots=True)
class AccountBinding:
    connection: Connection
    link: AccountLink


@dataclass(frozen=True, slots=True)
class AuditEntry:
    action: str
    target: UUID
    at: datetime


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    connections: tuple[Connection, ...]
    links: tuple[AccountLink, ...]
    activity: tuple[AuditEntry, ...]
