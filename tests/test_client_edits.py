import asyncio
import io
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from mcp.server.fastmcp import FastMCP
from PIL import Image

from sunhive_immich.adapters.client_edit_tools import register_client_edits
from sunhive_immich.application.client_edits import ClientEdits
from sunhive_immich.application.client_gallery import ClientGallery
from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.client_edits import ClientEditSource
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Asset, Scope, Unavailable
from sunhive_immich.domain.transfers import Media


def _png(color: str) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (2, 2), color=color).save(output, "PNG")
    return output.getvalue()


class _Fixture:
    def __init__(self):
        self.actor = Actor(uuid4(), uuid4())
        self.source = ClientEditSource(uuid4(), "generated-v1", datetime(2025, 2, 1, tzinfo=UTC))
        self.preview = _png("red")
        self.result = _png("blue")
        self.now = 10.0
        self.validated = []
        self.service = ClientEdits(self.actor, self.lookup, self.validate, clock=lambda: self.now)

    async def lookup(self, actor, asset):
        assert actor == self.actor and asset == self.source.asset
        return self.source

    async def validate(self, data):
        with Image.open(io.BytesIO(data)) as image:
            image.load()
        self.validated.append(data)

    async def reserve(self):
        return await self.service.reserve(self.actor, self.source, self.preview)


def test_exact_result_and_source_are_bound_and_cannot_be_claimed_twice():
    async def scenario():
        fixture = _Fixture()
        ticket = await fixture.reserve()
        for foreign in (Actor(uuid4(), fixture.actor.session), Actor(fixture.actor.owner, uuid4())):
            with pytest.raises(Unavailable):
                await fixture.service.accept(foreign, ticket.id, fixture.result)
        draft = await fixture.service.accept(fixture.actor, ticket.id, fixture.result)
        assert draft.actor == fixture.actor
        assert draft.source == fixture.source
        assert draft.preview_sha256 == digest(fixture.preview)
        assert draft.output_sha256 == digest(fixture.result)
        assert draft.media == Media.PNG and draft.content == fixture.result
        assert fixture.validated == [fixture.result]
        with pytest.raises(Unavailable):
            await fixture.service.accept(fixture.actor, ticket.id, fixture.result)

    asyncio.run(scenario())


def test_rejects_expired_stale_and_invalid_results():
    async def scenario():
        fixture = _Fixture()
        expired = await fixture.reserve()
        fixture.now = expired.expires
        with pytest.raises(Unavailable):
            await fixture.service.accept(fixture.actor, expired.id, fixture.result)
        stale = await fixture.reserve()
        fixture.source = replace(fixture.source, revision="generated-v2")
        with pytest.raises(Unavailable):
            await fixture.service.accept(fixture.actor, stale.id, fixture.result)
        invalid = await fixture.reserve()
        # A plausible header is insufficient without validation.
        with pytest.raises(Unavailable):
            await fixture.service.accept(
                fixture.actor, invalid.id, fixture.result[:16] + fixture.result[-12:]
            )
        assert not fixture.validated

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["revision", "expiry", "revoke"])
def test_result_is_not_released_if_source_changes_during_validation(change):
    async def scenario():
        fixture = _Fixture()
        entered = asyncio.Event()
        release = asyncio.Event()

        async def validate(data):
            entered.set()
            await release.wait()
            await fixture.validate(data)

        service = ClientEdits(fixture.actor, fixture.lookup, validate, clock=lambda: fixture.now)
        ticket = await service.reserve(fixture.actor, fixture.source, fixture.preview)
        task = asyncio.create_task(service.accept(fixture.actor, ticket.id, fixture.result))
        await entered.wait()
        with pytest.raises(Unavailable):
            await service.accept(fixture.actor, ticket.id, fixture.result)
        if change == "revision":
            fixture.source = replace(fixture.source, revision="generated-v2")
        elif change == "expiry":
            fixture.now = ticket.expires
        else:
            service.invalidate()
        release.set()
        with pytest.raises(Unavailable):
            await task

    asyncio.run(scenario())


class _Browse:
    def __init__(self, owner):
        self.scope = Scope(owner)
        self.renderer = SimpleNamespace(render=self.render)
        self.asset = Asset(
            uuid4(),
            owner,
            datetime(2025, 2, 1, tzinfo=UTC),
            "IMAGE",
            "timeline",
            False,
            False,
            False,
            False,
        )
        self.preview = self.render([_png("red")])
        self.authorized = True

    def render(self, inputs, *, sheet=False):
        assert not sheet
        output = io.BytesIO()
        with Image.open(io.BytesIO(inputs[0])) as picture:
            picture.convert("RGB").save(output, "JPEG")
        return output.getvalue()

    async def verify_session(self):
        if not self.authorized:
            raise Unavailable

    async def source_id(self, sheet, number):
        if sheet != "sheet" or number != 1 or not self.authorized:
            raise Unavailable
        return self.asset.id

    async def require_asset(self, asset):
        if asset != self.asset.id or not self.authorized:
            raise Unavailable
        return self.asset

    async def image(self, sheet, number):
        await self.source_id(sheet, number)
        return self.preview

    async def source(self, actor, asset):
        assert actor.owner == self.scope.owner
        item = await self.require_asset(asset)
        return ClientEditSource(asset, "generated-original-checksum", item.taken)


class _Review:
    allow = True

    async def confirm(self, plan):
        self.plan = plan
        return self.allow


def test_gallery_authorizes_before_resolving_attachment_and_rechecks_draft():
    async def scenario():
        actor = Actor(uuid4(), uuid4())
        browse = _Browse(actor.owner)
        reviewer = _Review()
        gallery = ClientGallery(actor, lambda: browse, reviewer, source=browse.source)
        fetched = []
        result = _png("blue")

        async def fetch():
            fetched.append(True)
            return result

        reviewer.allow = False
        with pytest.raises(Unavailable):
            await gallery.prepare("sheet", 1)
        reviewer.allow = True
        ticket, preview = await gallery.prepare("sheet", 1)
        assert preview == browse.preview
        assert reviewer.plan.actor == actor
        assert reviewer.plan.steps[0].before.content_digest == digest(preview)

        with pytest.raises(Unavailable):
            await gallery.receive(uuid4(), fetch)
        browse.authorized = False
        with pytest.raises(Unavailable):
            await gallery.receive(ticket, fetch)
        assert not fetched
        browse.authorized = True

        version = await gallery.receive(ticket, fetch)
        draft = await gallery.draft("sheet", 1, version)
        assert draft.content == result and draft.actor == actor
        assert draft.source.captured_at == browse.asset.taken
        assert await gallery.compare("sheet", 1, version) == (preview, browse.render([result]))
        with pytest.raises(Unavailable):
            await gallery.receive(ticket, fetch)
        assert fetched == [True]
        browse.asset = replace(browse.asset, taken=datetime(2026, 1, 1, tzinfo=UTC))
        with pytest.raises(Unavailable):
            await gallery.draft("sheet", 1, version)

    asyncio.run(scenario())


def test_edit_tools_advertise_only_host_file_parameters():
    async def scenario():
        actor = Actor(uuid4(), uuid4())
        browse = _Browse(actor.owner)
        gallery = ClientGallery(actor, lambda: browse, _Review(), source=browse.source)

        async def attachment(actor, file_id, url):
            raise AssertionError("Registration must not read an attachment")

        server = FastMCP("generated client edit")
        register_client_edits(server, gallery, attachment)
        tools = {tool.name: tool for tool in await server.list_tools()}
        assert set(tools) == {"edit_prepare", "edit_receive", "edit_compare"}
        assert tools["edit_receive"].meta == {"openai/fileParams": ["file"]}
        assert set(tools["edit_receive"].inputSchema["properties"]) == {"ticket", "file"}

    asyncio.run(scenario())
