"""Bind one authorized preview to one native client result without fetching a URL."""

import asyncio
from collections.abc import Awaitable, Callable
from time import monotonic
from uuid import UUID, uuid4

from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.client_edits import ClientEditDraft, ClientEditSource, ClientEditTicket
from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import Media, identify_original

_IMAGES = {Media.JPEG, Media.PNG, Media.WEBP}
_LIFETIME = 300
_CAPACITY = 4
_VALIDATION_TIMEOUT = 30


class ClientEdits:
    """Keep one bounded reservation set per authenticated owner and session.

    The lookup enforces current source visibility on each read. Validation must
    decode in the isolated worker and reject malformed or unsafe attachments.
    """

    def __init__(
        self,
        actor: Actor,
        lookup: Callable[[Actor, UUID], Awaitable[ClientEditSource]],
        validate: Callable[[bytes], Awaitable[None]],
        *,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if not actor.owner.int or not actor.session.int:
            raise Unavailable
        self._actor = actor
        self._lookup = lookup
        self._validate = validate
        self._clock = clock
        self._pending: dict[UUID, ClientEditTicket] = {}
        self._validating: set[UUID] = set()
        self._active = True

    def invalidate(self) -> None:
        """Revoke pending and in-flight handoffs when the authenticated session ends."""
        self._active = False
        self._pending.clear()

    def _require_actor(self, actor: Actor) -> None:
        if not self._active or self._actor != actor:
            raise Unavailable

    async def reserve(
        self, actor: Actor, source: ClientEditSource, prepared_preview: bytes
    ) -> ClientEditTicket:
        """Call only after disclosure approval, with the exact sanitized preview."""
        self._require_actor(actor)
        if (
            type(prepared_preview) is not bytes
            or len(prepared_preview) > PREVIEW_BYTES
            or identify_original(prepared_preview) not in _IMAGES
        ):
            raise Unavailable
        try:
            async with asyncio.timeout(_VALIDATION_TIMEOUT):
                current = await self._lookup(actor, source.asset)
        except Exception:
            raise Unavailable from None
        if current != source:
            raise Unavailable
        self._require_actor(actor)
        now = self._clock()
        self._pending = {key: item for key, item in self._pending.items() if item.expires > now}
        if len(self._pending) + len(self._validating) >= _CAPACITY:
            raise Unavailable
        ticket = ClientEditTicket(uuid4(), source, digest(prepared_preview), now + _LIFETIME)
        self._pending[ticket.id] = ticket
        return ticket

    async def accept(self, actor: Actor, ticket_id: UUID, content: bytes) -> ClientEditDraft:
        """Consume a ticket once and recheck the source after bounded image decoding."""
        self._require_actor(actor)
        ticket = self._pending.pop(ticket_id, None)
        if ticket is None or self._clock() >= ticket.expires:
            raise Unavailable
        self._validating.add(ticket_id)
        try:
            async with asyncio.timeout(_VALIDATION_TIMEOUT):
                await self._require_source(actor, ticket)
                media = identify_original(content)
                if media not in _IMAGES:
                    raise Unavailable
                await self._validate(content)
                await self._require_source(actor, ticket)
            return ClientEditDraft(
                actor, ticket.source, ticket.preview_sha256, digest(content), media, content
            )
        except Exception:
            # Host and decoder failures can contain sensitive attachment details.
            raise Unavailable from None
        finally:
            self._validating.discard(ticket_id)

    async def _require_source(self, actor: Actor, ticket: ClientEditTicket) -> None:
        self._require_actor(actor)
        if self._clock() >= ticket.expires:
            raise Unavailable
        if await self._lookup(actor, ticket.source.asset) != ticket.source:
            raise Unavailable
        self._require_actor(actor)
        if self._clock() >= ticket.expires:
            raise Unavailable
