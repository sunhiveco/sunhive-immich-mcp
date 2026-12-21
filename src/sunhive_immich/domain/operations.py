"""Value objects for a short-lived, single-session change preview."""

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

APPROVAL_SECONDS = 120
MAX_METADATA_BATCH = 200


class Action(StrEnum):
    REMOTE = "immich_write"
    RENAME_ALBUM = "rename_album"
    FAVORITE = "favorite"
    ORGANIZE = "organize"
    EXPORT = "export"
    UPLOAD = "upload"
    SAVE_VERSION = "save_version"


class Outcome(StrEnum):
    DENIED = "denied"
    EXPIRED = "expired"
    STALE = "stale"
    FAILED = "failed"
    UNCERTAIN = "uncertain"
    COMPLETE = "complete"


class Refused(Exception):
    """No change was applied. Never use for a timeout or unknown outcome."""


@dataclass(frozen=True, slots=True)
class Actor:
    owner: UUID
    session: UUID = field(repr=False)


@dataclass(frozen=True, slots=True)
class Change:
    """Canonical input, including any approved source hashes, destinations and options."""

    action: Action
    target: UUID
    arguments: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.action, Action)
            or not isinstance(self.target, UUID)
            or not self.target.int
            or type(self.arguments) is not bytes
            or not 0 < len(self.arguments) <= (45000 if self.action == Action.REMOTE else 8192)
        ):
            raise Refused


@dataclass(frozen=True, slots=True)
class State:
    revision: str
    content_digest: str
    inverse: Change | None = None

    def __post_init__(self) -> None:
        if any(
            type(s) is not str or not 0 < len(s) <= 256
            for s in (self.revision, self.content_digest)
        ):
            raise Refused


@dataclass(frozen=True, slots=True)
class Step:
    change: Change
    before: State

    @property
    def reversible(self) -> bool:
        return self.before.inverse is not None


@dataclass(frozen=True, slots=True)
class Plan:
    id: UUID
    actor: Actor
    steps: tuple[Step, ...]
    expires: float
    undo_of: UUID | None = None


@dataclass(frozen=True, slots=True)
class Result:
    plan_id: UUID
    outcome: Outcome
    completed: int
    total: int
    undo_of: UUID | None

    @property
    def partial(self) -> bool:
        return 0 < self.completed < self.total
