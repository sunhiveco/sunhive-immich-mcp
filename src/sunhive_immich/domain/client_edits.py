"""Source and result contracts for a native client edit."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import Media


@dataclass(frozen=True, slots=True)
class ClientEditSource:
    asset: UUID
    revision: str = field(repr=False)
    captured_at: datetime

    def __post_init__(self) -> None:
        if (
            type(self.asset) is not UUID
            or not self.asset.int
            or type(self.revision) is not str
            or not 0 < len(self.revision) <= 256
            or type(self.captured_at) is not datetime
            or self.captured_at.utcoffset() is None
        ):
            raise Unavailable


@dataclass(frozen=True, slots=True)
class ClientEditTicket:
    id: UUID = field(repr=False)
    source: ClientEditSource
    preview_sha256: str
    expires: float


@dataclass(frozen=True, slots=True)
class ClientEditDraft:
    """Exact validated output. The separate publication path still requires approval."""

    actor: Actor = field(repr=False)
    source: ClientEditSource
    preview_sha256: str
    output_sha256: str
    media: Media
    content: bytes = field(repr=False)
