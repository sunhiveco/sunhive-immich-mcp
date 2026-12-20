"""An account's effective, normalized read grants. No transport or credential state."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class Read(StrEnum):
    ACCOUNT = "identify account"
    ASSET = "inspect asset"
    ALBUM = "verify album"
    IMAGE = "view rendition"


@dataclass(frozen=True)
class Access:
    owner: UUID
    admin: bool
    operations: frozenset[Read]
    features: frozenset[str]
    # Never returned to clients. Rotate handles even on a change to unrelated scopes.
    revision: tuple[UUID, frozenset[str], str]

    def denial(self, required: frozenset[Read], features: frozenset[str]) -> str | None:
        missing = required - self.operations
        if missing:
            return "Missing permission to " + ", ".join(sorted(missing))
        if not features <= self.features:
            return "Feature unavailable"
        return None
