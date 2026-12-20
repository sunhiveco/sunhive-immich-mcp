"""Read-only tool policy for the optional capability profile."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sunhive_immich.domain.access import Access, Read
from sunhive_immich.domain.photos import Unavailable

ACCOUNT = frozenset({Read.ACCOUNT})
INSPECT = ACCOUNT | {Read.ASSET, Read.ALBUM}
IMAGE = INSPECT | {Read.IMAGE}
DIAGNOSTIC = "auth_capabilities"


@dataclass(frozen=True)
class Rule:
    name: str
    required: frozenset[Read]
    limit: int
    features: frozenset[str] = frozenset()
    requires_sheet: bool = False
    effect: Literal["read"] = "read"
    approval: Literal["profile"] = "profile"


RULES = (
    Rule("library_capabilities", ACCOUNT, 1),
    Rule("search_photos", INSPECT, 25),
    Rule("search_count", INSPECT, 100),
    Rule("library_inspect", INSPECT, 25, requires_sheet=True),
    Rule("library_relations", INSPECT, 50, requires_sheet=True),
    Rule("asset_thumbnail", IMAGE, 1, requires_sheet=True),
    Rule("asset_contact_sheet", IMAGE, 25, requires_sheet=True),
    Rule("asset_preview", IMAGE, 1, requires_sheet=True),
    Rule("asset_previews", IMAGE, 4, requires_sheet=True),
)
NAMES = frozenset(rule.name for rule in RULES)


@dataclass(frozen=True)
class Decision:
    access: Access | None
    available: frozenset[str]
    hidden: tuple[tuple[str, str], ...]

    def explain(self) -> dict[str, object]:
        return {
            "available": sorted(self.available),
            "hidden": dict(self.hidden),
            "features": sorted(self.access.features) if self.access else [],
            "limits": {rule.name: rule.limit for rule in RULES if rule.name in self.available},
            "writes": False,
        }


class Registry:
    def __init__(
        self,
        read: Callable[[], Awaitable[Access]],
        owner: UUID,
        allowed: frozenset[str] | None = None,
    ):
        self._read = read
        self.owner = owner
        self.allowed = NAMES if allowed is None else allowed
        if not self.allowed <= NAMES:
            raise Unavailable

    async def evaluate(self) -> Decision:
        try:
            snapshot = await self._read()
            access = snapshot if snapshot.owner == self.owner else None
        except Unavailable:
            access = None
        available = {DIAGNOSTIC}
        hidden = []
        for rule in RULES:
            reason: str | None
            if access is None:
                reason = "Identity or access unavailable"
            elif rule.name not in self.allowed:
                reason = "Disabled by local policy"
            elif rule.requires_sheet and "search_photos" not in available:
                reason = "Requires an authorized search"
            else:
                reason = access.denial(rule.required, rule.features)
            if reason:
                hidden.append((rule.name, reason))
            else:
                available.add(rule.name)
        return Decision(access, frozenset(available), tuple(hidden))
