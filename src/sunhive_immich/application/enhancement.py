"""Obtain one local human decision per generation. Never expose a reusable approval."""

import asyncio
from collections.abc import Callable
from hashlib import sha256
from time import monotonic
from uuid import UUID, uuid4

from sunhive_immich.application.processing import Processor
from sunhive_immich.domain.enhancement import EnhancedPreview, EnhancementPlan, LocalModel
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.processing import EditRecipe
from sunhive_immich.ports.enhancement import (
    AuthorizedPreview,
    EnhancementReviewer,
    LocalImageProvider,
)


class Enhancement:
    """Use one instance per session, with a trusted, explicitly enabled local model."""

    def __init__(
        self,
        actor: Actor,
        source: AuthorizedPreview,
        reviewer: EnhancementReviewer,
        provider: LocalImageProvider,
        processor: Processor,
        *,
        enabled: LocalModel | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if not actor.owner.int or not actor.session.int:
            raise Unavailable
        self._actor = actor
        self._source = source
        self._reviewer = reviewer
        self._provider = provider
        self._processor = processor
        self._enabled = enabled
        self._clock = clock
        self._busy = asyncio.Lock()

    def invalidate(self) -> None:
        """Revoke pending approval and discard any result still in progress."""
        self._enabled = None

    def _model(self) -> LocalModel:
        model = self._enabled
        if type(model) is not LocalModel or self._provider.identity != model:
            raise Unavailable
        return model

    async def _load(self, asset: UUID) -> bytes:
        source = await self._source.load(self._actor, asset)
        return await self._processor.preview(source, EditRecipe())

    async def run(self, asset: UUID, prompt: str) -> EnhancedPreview:
        if (
            self._busy.locked()
            or type(asset) is not UUID
            or not asset.int
            or type(prompt) is not str
            or not 1 <= len(prompt) <= 1000
            or not prompt.strip()
            or not prompt.isprintable()
            or len(prompt.encode()) > 2048
        ):
            raise Unavailable
        try:
            async with self._busy, asyncio.timeout(120):
                model = self._model()
                jpeg = await self._load(asset)
                plan = EnhancementPlan(
                    uuid4(),
                    self._actor,
                    asset,
                    self._model(),
                    sha256(jpeg).hexdigest(),
                    prompt,
                    self._clock() + 60,
                )
                async with asyncio.timeout(60):
                    if await self._reviewer.confirm(plan, jpeg) is not True:
                        raise Unavailable
                    if self._clock() >= plan.expires or self._model() != model:
                        raise Unavailable
                    if await self._load(asset) != jpeg:
                        raise Unavailable
                if self._clock() >= plan.expires or self._model() != model:
                    raise Unavailable
                async with asyncio.timeout(plan.seconds):
                    raw = await self._provider.generate(
                        jpeg, prompt, max_bytes=plan.max_bytes, seconds=plan.seconds
                    )
                output = await self._processor.preview(raw, EditRecipe())
                if await self._load(asset) != jpeg or self._model() != model:
                    raise Unavailable
                return EnhancedPreview(
                    plan.request,
                    self._actor,
                    asset,
                    model,
                    plan.input_sha256,
                    sha256(output).hexdigest(),
                    output,
                )
        except Exception:
            # Provider exceptions may include the prompt or raw transport data.
            raise Unavailable from None
