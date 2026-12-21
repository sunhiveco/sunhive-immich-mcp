"""Canonical, bounded descriptions of remote library changes."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from uuid import UUID

from sunhive_immich.domain.metadata import asset_limit
from sunhive_immich.domain.operations import Action, Change, Refused


def canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str
    ).encode()


def fingerprint(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


@dataclass(frozen=True, slots=True)
class Intent:
    action: str
    target: UUID | None = None
    ids: tuple[UUID, ...] = ()
    value: str = ""
    related: UUID | None = None

    def __post_init__(self) -> None:
        if (
            not re.fullmatch("[a-z][a-z0-9_]{1,48}", self.action)
            or type(self.ids) is not tuple
            or len(self.ids)
            > (
                1000
                if self.action in {"album_create", "album_add", "album_remove", "event_file"}
                else asset_limit(self.action)
            )
            or len(set(self.ids)) != len(self.ids)
            or any(type(i) is not UUID or not i.int for i in self.ids)
            or any(
                i is not None and (type(i) is not UUID or not i.int)
                for i in (self.target, self.related)
            )
            or type(self.value) is not str
            or len(self.value) > 2048
        ):
            raise Refused

    def change(self, owner: UUID) -> Change:
        return Change(Action.REMOTE, self.target or owner, canonical(asdict(self)))
