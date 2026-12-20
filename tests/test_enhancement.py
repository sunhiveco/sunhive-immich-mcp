import asyncio
import io
from hashlib import sha256
from uuid import uuid4

import pytest
from PIL import Image

from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.enhancement import Enhancement
from sunhive_immich.application.processing import Processor
from sunhive_immich.domain.enhancement import LocalModel
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable

MODEL = LocalModel("fixture", "synthetic", "1")
ACTOR = Actor(uuid4(), uuid4())
ASSET = uuid4()
PROMPT = "Example private instructions"


def jpeg(color):
    stream = io.BytesIO()
    exif = Image.Exif()
    exif[270] = "hidden marker"
    Image.new("RGB", (32, 32), color).save(stream, format="JPEG", exif=exif)
    return stream.getvalue()


class Fixture:
    identity = MODEL
    now = 0
    calls = 0
    reviews = 0
    allow = True
    source = jpeg("blue")
    result = jpeg("green")

    def service(self, enabled=MODEL):
        return Enhancement(
            ACTOR, self, self, self, Processor(Renderer()), enabled=enabled, clock=lambda: self.now
        )

    async def load(self, actor, asset):
        assert actor == ACTOR and asset == ASSET
        return self.source

    async def confirm(self, plan, preview):
        self.reviews += 1
        self.plan = plan
        self.preview = preview
        return self.allow

    async def generate(self, image, prompt, *, max_bytes, seconds):
        self.calls += 1
        assert self.preview == image and b"hidden marker" not in image
        assert self.plan.prompt == prompt == PROMPT
        assert max_bytes == 1_500_000 and seconds == 30
        return self.result


def test_single_use_approval_and_redacted_provenance():
    async def flow():
        fixture = Fixture()
        service = fixture.service()
        output = await service.run(ASSET, PROMPT)
        assert output.model == MODEL and output.actor == ACTOR and output.asset == ASSET
        assert output.request == fixture.plan.request
        assert output.input_sha256 == sha256(fixture.preview).hexdigest()
        assert output.output_sha256 == sha256(output.jpeg).hexdigest()
        assert output.requires_review and output.ai_generated
        assert b"hidden marker" not in output.jpeg
        assert PROMPT not in repr(output) + repr(fixture.plan)
        fixture.allow = False
        with pytest.raises(Unavailable):
            await service.run(ASSET, PROMPT)
        assert fixture.plan.request != output.request
        assert fixture.calls == 1 and fixture.reviews == 2

    asyncio.run(flow())


@pytest.mark.parametrize("reason", ["off", "expired", "changed", "revision", "revoked", "truthy"])
def test_denied_before_generation(reason):
    class ChangeDuringReview(Fixture):
        async def confirm(self, plan, preview):
            if reason == "expired":
                self.now = plan.expires
            if reason == "changed":
                self.source = jpeg("red")
            if reason == "revision":
                self.identity = LocalModel("fixture", "synthetic", "2")
            if reason == "revoked":
                service.invalidate()
            return 1 if reason == "truthy" else True

    fixture = ChangeDuringReview()
    service = fixture.service(None if reason == "off" else MODEL)
    with pytest.raises(Unavailable):
        asyncio.run(service.run(ASSET, PROMPT))
    assert fixture.calls == 0


@pytest.mark.parametrize("result", [b"\xff\xd8broken", b"\xff\xd8" + b"x" * 1_500_000])
def test_invalid_provider_output_no_retry(result):
    fixture = Fixture()
    fixture.result = result
    with pytest.raises(Unavailable):
        asyncio.run(fixture.service().run(ASSET, PROMPT))
    assert fixture.calls == 1


def test_busy_and_cancel():
    class Waiting(Fixture):
        async def generate(self, *args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

    async def flow():
        service = Waiting().service()
        task = asyncio.create_task(service.run(ASSET, PROMPT))
        await asyncio.wait_for(entered.wait(), 10)
        with pytest.raises(Unavailable):
            await service.run(ASSET, PROMPT)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    entered = asyncio.Event()
    asyncio.run(flow())


@pytest.mark.parametrize("prompt", [" ", "ab\x00c", "x" * 1001, "🍎" * 513])
def test_invalid_prompt(prompt):
    fixture = Fixture()
    with pytest.raises(Unavailable):
        asyncio.run(fixture.service().run(ASSET, prompt))
    assert fixture.reviews == fixture.calls == 0
