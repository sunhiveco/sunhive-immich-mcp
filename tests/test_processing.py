import asyncio
import io
import sys

import pytest
from PIL import Image

from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.processing import Processor
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.processing import EditRecipe


def sample():
    stream = io.BytesIO()
    exif = Image.Exif()
    exif[270] = "synthetic marker"
    Image.new("RGB", (160, 80), (200, 80, 20)).save(stream, format="JPEG", exif=exif)
    return stream.getvalue()


@pytest.mark.parametrize(
    "options",
    [
        {"max_edge": 31},
        {"max_edge": 1025},
        {"brightness": -1},
        {"contrast": 201},
        {"saturation": 1.5},
        {"rotation": 45},
        {"rotation": False},
    ],
)
def test_recipe_is_bounded(options):
    with pytest.raises(Unavailable):
        EditRecipe(**options)


def test_preview_and_probe():
    async def flow():
        worker = Processor(Renderer())
        assert await worker.health()
        source = sample()
        result = await worker.preview(
            source, EditRecipe(max_edge=80, rotation=90, brightness=50, contrast=120, saturation=0)
        )
        assert source == sample()
        assert b"synthetic marker" not in result
        with Image.open(io.BytesIO(result)) as output:
            assert output.format == "JPEG" and output.size == (40, 80)
            assert not output.getexif()
            pixel = output.getpixel((10, 10))
            assert max(pixel) - min(pixel) < 3
            assert 35 < pixel[0] < 65
        with pytest.raises(Unavailable):
            await worker.preview(b"\xff\xd8invalid", EditRecipe())
        assert Renderer.dimensions(await worker.preview(source, EditRecipe())) == (160, 80)

    asyncio.run(flow())


def test_queue_saturation_and_cancellation():
    class BlockingWorker:
        def __init__(self):
            self.busy = asyncio.Event()
            self.active = 0

        async def edit(self, jpeg, recipe):
            self.active += 1
            if self.active == 2:
                self.busy.set()
            try:
                await asyncio.Event().wait()
            finally:
                self.active -= 1

        async def probe(self):
            return True

    async def flow():
        worker = BlockingWorker()
        processor = Processor(worker)
        tasks = [asyncio.create_task(processor.preview(sample(), EditRecipe())) for _ in range(2)]
        await asyncio.wait_for(worker.busy.wait(), 2)
        with pytest.raises(Unavailable):
            await processor.preview(sample(), EditRecipe())
        assert not await processor.health()
        for task in tasks:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert worker.active == 0
        assert await processor.health()

    asyncio.run(flow())


def test_real_child_is_reaped_on_cancel(monkeypatch):
    async def flow():
        launched = asyncio.Event()
        children = []
        launch = asyncio.create_subprocess_exec

        async def record(*args, **kwargs):
            assert kwargs["env"] == {}
            child = await launch(*args, **kwargs)
            children.append(child)
            launched.set()
            return child

        monkeypatch.setattr(asyncio, "create_subprocess_exec", record)
        renderer = Renderer()
        monkeypatch.setattr(
            renderer,
            "_command",
            lambda mode: [sys.executable, "-I", "-c", "import time; time.sleep(12)"],
        )
        worker = Processor(renderer)
        task = asyncio.create_task(worker.preview(sample(), EditRecipe()))
        await asyncio.wait_for(launched.wait(), 4)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert children[0].returncode is not None

    asyncio.run(flow())


def test_rejects_non_jpeg_or_oversized_preview():
    async def flow():
        processor = Processor(Renderer())
        for value in (b"", b"not an image", b"\xff\xd8" + b"x" * 1_500_000):
            with pytest.raises(Unavailable):
                await processor.preview(value, EditRecipe())

    asyncio.run(flow())
