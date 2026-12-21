"""Reviewed source disclosure and comparison for one client-generated draft."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from time import monotonic
from uuid import UUID, uuid4

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.client_edits import ClientEdits
from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.client_edits import ClientEditDraft, ClientEditSource, ClientEditTicket
from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.operations import (
    APPROVAL_SECONDS,
    Action,
    Actor,
    Change,
    Plan,
    State,
    Step,
)
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import Media, identify_original
from sunhive_immich.ports.operations import Reviewer


@dataclass(frozen=True, slots=True)
class _Selection:
    browse: Browse
    sheet: str
    number: int


@dataclass(frozen=True, slots=True)
class _ActiveEdit:
    selection: _Selection
    handoff: ClientEdits
    ticket: ClientEditTicket
    preview: bytes = field(repr=False)
    comparison: Callable[[], bytes | None] = field(repr=False)


@dataclass(frozen=True, slots=True)
class _Draft:
    edit: _ActiveEdit
    id: str
    content: ClientEditDraft
    preview: bytes = field(repr=False)


class ClientGallery:
    """Use a private reviewer before disclosure and reauthorize each retained result."""

    def __init__(
        self,
        actor: Actor,
        current: Callable[[], Browse],
        reviewer: Reviewer,
        *,
        source: Callable[[Actor, UUID], Awaitable[ClientEditSource]],
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self.actor = actor
        self._current = current
        self._reviewer = reviewer
        self._source = source
        self._clock = clock
        self._busy = asyncio.Lock()
        self._pending: _ActiveEdit | None = None
        self._draft: _Draft | None = None
        self._generation = 0
        self._timer: asyncio.TimerHandle | None = None

    def clear(self) -> None:
        """Invalidate the handoff and draft upon capability or session changes."""
        self._generation += 1
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._pending is not None:
            self._pending.handoff.invalidate()
        self._pending = None
        self._draft = None

    async def _snapshot(self, selection: _Selection) -> tuple[ClientEditSource, bytes]:
        browse = selection.browse
        if self._current() is not browse or browse.scope.owner != self.actor.owner:
            raise Unavailable
        await browse.verify_session()
        asset_id = await browse.source_id(selection.sheet, selection.number)
        before = await browse.require_asset(asset_id)
        if before.owner != self.actor.owner or before.kind != "IMAGE":
            raise Unavailable
        source = await self._source(self.actor, asset_id)
        if source.asset != asset_id:
            raise Unavailable
        preview = await browse.image(selection.sheet, selection.number)
        after = await browse.require_asset(asset_id)
        if (
            before != after
            or await browse.source_id(selection.sheet, selection.number) != asset_id
            or await self._source(self.actor, asset_id) != source
            or self._current() is not browse
        ):
            raise Unavailable
        return source, preview

    async def prepare(self, sheet: str, number: int) -> tuple[UUID, bytes]:
        """Review the exact sanitized source before releasing an edit ticket and its pixels."""
        if self._busy.locked():
            raise Unavailable
        async with self._busy, asyncio.timeout(APPROVAL_SECONDS):
            generation = self._generation
            selection = _Selection(self._current(), sheet, number)
            source, preview = await self._snapshot(selection)
            preview_sha256 = digest(preview)
            deadline = self._clock() + APPROVAL_SECONDS
            change = Change(
                Action.EXPORT,
                source.asset,
                json.dumps(
                    {
                        "destination": "connected ChatGPT client",
                        "content": "single sanitized JPEG preview",
                        "sha256": preview_sha256,
                    },
                    sort_keys=True,
                ).encode(),
            )
            plan = Plan(
                uuid4(),
                self.actor,
                (Step(change, State(source.revision, preview_sha256)),),
                deadline,
            )
            if await self._reviewer.confirm(plan) is not True:
                raise Unavailable
            if self._generation != generation or self._clock() >= deadline:
                raise Unavailable

            async def lookup(actor: Actor, asset: UUID) -> ClientEditSource:
                if actor != self.actor or asset != source.asset:
                    raise Unavailable
                current, image = await self._snapshot(selection)
                if digest(image) != preview_sha256:
                    raise Unavailable
                return current

            # The worker renders a sanitized comparison without changing upload bytes.
            comparison: bytes | None = None

            async def validate(content: bytes) -> None:
                nonlocal comparison
                output = await asyncio.to_thread(
                    selection.browse.renderer.render, [content], sheet=False
                )
                if len(output) > PREVIEW_BYTES or identify_original(output) != Media.JPEG:
                    raise Unavailable
                comparison = output

            handoff = ClientEdits(self.actor, lookup, validate, clock=self._clock)
            ticket = await handoff.reserve(self.actor, source, preview)
            if self._generation != generation or self._clock() >= deadline:
                raise Unavailable
            self.clear()
            self._pending = _ActiveEdit(selection, handoff, ticket, preview, lambda: comparison)
            self._timer = asyncio.get_running_loop().call_later(
                max(0, ticket.expires - self._clock()), self.clear
            )
            return ticket.id, preview

    async def receive(self, ticket_id: UUID, read: Callable[[], Awaitable[bytes]]) -> str:
        """Resolve trusted host bytes only after checking the caller's pending edit."""
        if self._busy.locked():
            raise Unavailable
        try:
            async with self._busy, asyncio.timeout(30):
                active = self._pending
                if (
                    active is None
                    or active.ticket.id != ticket_id
                    or self._clock() >= active.ticket.expires
                ):
                    raise Unavailable
                source, preview = await self._snapshot(active.selection)
                if (
                    self._pending is not active
                    or source != active.ticket.source
                    or digest(preview) != active.ticket.preview_sha256
                    or self._clock() >= active.ticket.expires
                ):
                    raise Unavailable
                content = await read()
                if self._pending is not active:
                    raise Unavailable
                try:
                    draft = await active.handoff.accept(self.actor, ticket_id, content)
                    comparison = active.comparison()
                    if self._pending is not active or comparison is None:
                        raise Unavailable
                    version = uuid4().hex
                    self._draft = _Draft(active, version, draft, comparison)
                    return version
                finally:
                    if self._pending is active:
                        self._pending = None
        except Exception:
            raise Unavailable from None

    async def _require_draft(self, sheet: str, number: int, version: str) -> _Draft:
        draft = self._draft
        if (
            draft is None
            or draft.id != version
            or (draft.edit.selection.sheet, draft.edit.selection.number) != (sheet, number)
            or self._clock() >= draft.edit.ticket.expires
        ):
            raise Unavailable
        source, preview = await self._snapshot(draft.edit.selection)
        if (
            draft is not self._draft
            or source != draft.content.source
            or digest(preview) != draft.content.preview_sha256
            or self._clock() >= draft.edit.ticket.expires
        ):
            raise Unavailable
        return draft

    async def draft(self, sheet: str, number: int, version: str) -> ClientEditDraft:
        return (await self._require_draft(sheet, number, version)).content

    async def compare(self, sheet: str, number: int, version: str) -> tuple[bytes, bytes]:
        draft = await self._require_draft(sheet, number, version)
        return draft.edit.preview, draft.preview
