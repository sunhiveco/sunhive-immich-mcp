import io

import pytest
from PIL import Image, ImageCms

from sunhive_immich.adapters.render import ContainerRenderer, Renderer, dimensions
from sunhive_immich.domain.photos import Unavailable


def encode(image, format="PNG", **kwargs):
    stream = io.BytesIO()
    image.save(stream, format, **kwargs)
    return stream.getvalue()


def test_orientation_profile_and_metadata():
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "private fixture"
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    source = encode(Image.new("RGB", (90, 35), "green"), exif=exif, icc_profile=profile)
    rendered = Renderer().render([source], sheet=False)
    with Image.open(io.BytesIO(rendered)) as output:
        assert output.size == (35, 90)
        assert not output.getexif()
        assert "icc_profile" not in output.info
        assert b"private fixture" not in rendered


def test_transparent_content_is_flattened():
    source = encode(Image.new("RGBA", (20, 20), (255, 0, 0, 0)))
    with Image.open(io.BytesIO(Renderer().render([source], sheet=False))) as image:
        assert image.getpixel((10, 10))[0] < 40


def test_sheet_limits_and_resize():
    thumb = encode(Image.new("RGB", (32, 64)))
    preview = encode(Image.new("RGB", (2048, 1024)))
    with Image.open(io.BytesIO(Renderer().render([thumb] * 25, sheet=True))) as image:
        assert image.size == (1200, 1020)
    with Image.open(io.BytesIO(Renderer().render([preview], sheet=False))) as image:
        assert image.size == (1024, 512)


@pytest.mark.parametrize(
    "frame",
    [
        b"\xff\x0a\x00",
        b"invalid",
        encode(Image.new("RGB", (8, 8)), "TIFF"),
        encode(Image.new("RGB", (513, 1))),
        encode(Image.new("I;16", (8, 8))),
        encode(Image.new("RGB", (8, 8)), icc_profile=b"invalid icc"),
        encode(Image.new("RGB", (8, 8))) + b"hdrgm:Version",
        encode(
            Image.new("RGB", (8, 8)),
            save_all=True,
            append_images=[Image.new("RGB", (8, 8), "red")],
        ),
    ],
)
def test_unsupported_media_fails_closed(frame):
    with pytest.raises(Unavailable):
        Renderer().render([frame], sheet=True)


@pytest.mark.parametrize(
    ("frames", "sheet"),
    [([], True), ([b"x"] * 26, True), ([b"x"] * 2, False), ([b"x" * 300_001], True)],
)
def test_invalid_input_never_launches_worker(monkeypatch, frames, sheet):
    def unexpected(*args, **kwargs):
        pytest.fail("invalid frame reached decoder")

    monkeypatch.setattr("subprocess.run", unexpected)
    with pytest.raises(Unavailable):
        Renderer().render(frames, sheet=sheet)


def test_single_thumbnail_enforces_media_policy():
    renderer = Renderer()
    thumb = encode(Image.new("RGB", (512, 256)))
    assert dimensions(renderer.render([thumb], thumbnail=True)) == (320, 160)
    assert dimensions(renderer.render([thumb])) == (512, 256)
    small = encode(Image.new("RGB", (48, 16)))
    assert dimensions(renderer.render([small], thumbnail=True)) == (48, 16)
    with pytest.raises(Unavailable):
        renderer.render([encode(Image.new("RGB", (513, 8)))], thumbnail=True)
    with pytest.raises(Unavailable):
        renderer.render([thumb], sheet=True, thumbnail=True)
    with pytest.raises(Unavailable):
        renderer.render([thumb, small], thumbnail=True)
    with pytest.raises(Unavailable):
        renderer.render([b"x" * 300_001], thumbnail=True)
    with pytest.raises(Unavailable):
        dimensions(b"bad header")


def test_container_worker_rejects_mutable_tags_and_has_no_mounts():
    with pytest.raises(ValueError):
        ContainerRenderer("demo:latest")
    command = ContainerRenderer("sha256:" + "a" * 64)._command("preview")
    for flag in (
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--pull=never",
        "--user=65532:65532",
        "--log-driver=none",
    ):
        assert flag in command
    assert not any(opt.startswith(("--env", "--mount", "--volume", "-v", "-e")) for opt in command)
