from typing import Protocol
from uuid import UUID

from sunhive_immich.domain.enhancement import EnhancementPlan, LocalModel
from sunhive_immich.domain.operations import Actor


class AuthorizedPreview(Protocol):
    async def load(self, actor: Actor, asset: UUID) -> bytes:
        """Reauthorize and return a sanitized preview. Never fetch an original."""
        ...


class EnhancementReviewer(Protocol):
    async def confirm(self, plan: EnhancementPlan, jpeg: bytes) -> bool:
        """Show the exact image, prompt, provider, limits and terms to a human locally."""
        ...


class LocalImageProvider(Protocol):
    @property
    def identity(self) -> LocalModel: ...

    async def generate(self, jpeg: bytes, prompt: str, *, max_bytes: int, seconds: int) -> bytes:
        """Run offline, retain nothing, cap output while reading and reap on cancellation."""
        ...
