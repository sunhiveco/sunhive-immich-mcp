"""Single-image, local-only AI preview contracts."""

import re
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable


@dataclass(frozen=True, slots=True)
class LocalModel:
    provider: str
    model: str
    revision: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not re.fullmatch(r"[a-zA-Z0-9._-]{1,96}", value)
            for value in (self.provider, self.model, self.revision)
        ):
            raise Unavailable


@dataclass(frozen=True, slots=True)
class EnhancementPlan:
    request: UUID
    actor: Actor
    asset: UUID
    model: LocalModel
    input_sha256: str
    prompt: str = field(repr=False)
    expires: float
    seconds: int = 30
    max_bytes: int = PREVIEW_BYTES


@dataclass(frozen=True, slots=True)
class EnhancedPreview:
    request: UUID
    actor: Actor
    asset: UUID
    model: LocalModel
    input_sha256: str
    output_sha256: str
    jpeg: bytes = field(repr=False)
    ai_generated: Literal[True] = field(default=True, init=False)
    requires_review: Literal[True] = field(default=True, init=False)
