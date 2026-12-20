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
        {"crop": (60, 0, 50, 100)},
        {"crop": (0, 0, 101, 100)},
        {"preset": "unknown"},
        {"mirror": 1},
        {"sharpness": 201},
        {"warmth": -101},
        {"highlights": 101},
        {"straighten": 16},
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


def encode_sample(image):
    data = io.BytesIO()
    image.save(data, format="JPEG", quality=95)
    return data.getvalue()


def test_batch_edits_and_geometry():
    async def flow():
        worker = Processor(Renderer())
        sources = [sample(), sample()]
        outputs = await worker.batch(
            sources,
            EditRecipe(preset="monochrome", mirror=True, crop=(25, 0, 75, 100), sharpness=130),
        )
        assert len(outputs) == 2
        assert outputs[0] == outputs[1]
        with Image.open(io.BytesIO(outputs[0])) as im:
            assert im.size == (80, 80)
            pixel = im.getpixel((0, 0))
            assert max(pixel) - min(pixel) < 3
            assert not im.getexif()
        warm = await worker.preview(
            sample(), EditRecipe(preset="warm", straighten=5, shadows=5, highlights=-5)
        )
        cool = await worker.preview(
            sample(), EditRecipe(preset="cool", straighten=5, shadows=5, highlights=-5)
        )
        with Image.open(io.BytesIO(warm)) as a, Image.open(io.BytesIO(cool)) as b:
            assert a.width < 160 and a.height < 80
            assert a.getpixel((10, 10))[0] > b.getpixel((10, 10))[0]
        with pytest.raises(Unavailable):
            await worker.batch(sources + [b"\xff\xd8invalid"], EditRecipe())
        with pytest.raises(Unavailable):
            await worker.batch([sample()] * 5, EditRecipe())

    asyncio.run(flow())


def test_panorama_auto_order_and_fusion():
    import random

    from PIL import ImageEnhance

    async def flow():
        worker = Processor(Renderer())
        scene = Image.frombytes("L", (240, 96), random.Random(5).randbytes(240 * 96))
        left = scene.crop((0, 0, 160, 96))
        right = scene.crop((80, 0, 240, 96))
        panorama = await worker.compose([encode_sample(right), encode_sample(left)], "panorama")
        with Image.open(io.BytesIO(panorama)) as image:
            assert image.size == scene.size
            assert abs(image.convert("L").getpixel((20, 50)) - scene.getpixel((20, 50))) < 20
        dark = ImageEnhance.Brightness(left).enhance(0.65)
        fusion = await worker.compose([encode_sample(left), encode_sample(dark)], "fusion")
        assert Renderer.dimensions(fusion) == left.size
        with pytest.raises(Unavailable):
            await worker.compose([encode_sample(left), encode_sample(right)], "fusion")

    asyncio.run(flow())


def test_composition_guards():
    async def flow():
        worker = Processor(Renderer())
        for mode in ("panorama", "fusion"):
            with pytest.raises(Unavailable):
                await worker.compose([sample(), sample()], mode)
        for count in (1, 5):
            with pytest.raises(Unavailable):
                await worker.compose([sample()] * count, "collage")
        sheet = await worker.compose([sample()] * 3, "collage")
        assert Renderer.dimensions(sheet) == (1024, 1024)
        assert b"synthetic marker" not in sheet

    asyncio.run(flow())
