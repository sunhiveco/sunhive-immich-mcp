"""Decode bounded, untrusted renditions in a fresh interpreter without session state."""

import io
import re
import subprocess
import sys
from math import ceil
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps

_MAX_OUTPUT = 1_500_000
_MAX_PROFILE = 512_000
_BACKGROUND = "#142233"


def dimensions(data: bytes) -> tuple[int, int]:
    """Inspect the header of a locally generated JPEG, never upstream bytes."""
    from sunhive_immich.domain.photos import Unavailable

    try:
        with Image.open(io.BytesIO(data), formats=["JPEG"]) as output:
            return output.size
    except (OSError, ValueError, Image.DecompressionBombError):
        raise Unavailable from None


class Renderer:
    dimensions = staticmethod(dimensions)

    def _command(self, mode: str) -> list[str]:
        return [sys.executable, "-I", str(Path(__file__).resolve()), mode]

    def render(self, frames: list[bytes], *, sheet: bool = False, thumbnail: bool = False) -> bytes:
        from sunhive_immich.domain.photos import Unavailable

        if (sheet and thumbnail) or not 1 <= len(frames) <= (25 if sheet else 1):
            raise Unavailable
        limit = 300_000 if sheet or thumbnail else 4_000_000
        if any(not 0 < len(frame) <= limit for frame in frames):
            raise Unavailable
        # Only framed bytes cross the process boundary. No file paths, tokens or pickle.
        payload = b"".join(len(frame).to_bytes(4) + frame for frame in frames)
        try:
            result = subprocess.run(
                self._command("sheet" if sheet else "thumbnail" if thumbnail else "preview"),
                input=payload,
                env={},
                stderr=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                timeout=8,
                check=True,
            )
        except subprocess.TimeoutExpired:
            raise Unavailable("Renderer timed out") from None
        except subprocess.CalledProcessError as exc:
            raise Unavailable(f"Renderer exit status {exc.returncode}") from None
        except (subprocess.SubprocessError, OSError):
            raise Unavailable("Renderer launch failed") from None
        if not (0 < len(result.stdout) <= _MAX_OUTPUT):
            raise Unavailable
        return result.stdout


class ContainerRenderer(Renderer):
    """Launch a disposable worker by immutable local image ID. No mounts or key inheritance."""

    def __init__(self, image_id: str):
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image_id):
            raise ValueError("Expected an immutable local image ID")
        self._image_id = image_id

    def _command(self, mode: str) -> list[str]:
        return [
            "/usr/bin/docker",
            "run",
            "--rm",
            "-i",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65532:65532",
            "--pids-limit=24",
            "--memory=512m",
            "--cpus=1",
            "--log-driver=none",
            "--entrypoint=/app/.venv/bin/python",
            self._image_id,
            "-I",
            "-m",
            "sunhive_immich.adapters.render",
            mode,
        ]


def _decode(frame: bytes, sheet: bool, thumbnail: bool = False) -> Image.Image:
    # Pillow can reduce a 16-bit RGB PNG to 8-bit before exposing its mode.
    if frame.startswith(b"\x89PNG\r\n\x1a\n") and (frame[24] > 8 or b"cICP" in frame):
        raise ValueError
    if any(marker in frame for marker in (b"hdrgm:", b"hdr-gain-map", b"urn:iso:std:iso:ts:21496")):
        raise ValueError
    with Image.open(io.BytesIO(frame), formats=["JPEG", "PNG", "WEBP"]) as src:
        if (
            max(src.size) > (512 if sheet or thumbnail else 2048)
            or getattr(src, "n_frames", 1) != 1
        ):
            raise ValueError
        if src.mode not in {"RGB", "RGBA", "P", "L", "LA"}:
            raise ValueError
        oriented = ImageOps.exif_transpose(src)
        profile = oriented.info.get("icc_profile")
        rgba = oriented.convert("RGBA")
        rgb = rgba.convert("RGB")
        if profile is not None:
            if not isinstance(profile, bytes) or not 0 < len(profile) <= _MAX_PROFILE:
                raise ValueError
            source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            target = ImageCms.createProfile("sRGB")
            transform = ImageCms.buildTransform(source, target, "RGB", "RGB")
            converted = ImageCms.applyTransform(rgb, transform)
            if converted is None:
                raise ValueError
            rgb = converted
        # Flatten transparency before resizing so hidden pixels cannot leak into previews.
        photo = Image.new("RGB", oriented.size, _BACKGROUND)
        photo.paste(rgb, mask=rgba.getchannel("A"))
        edge = 320 if thumbnail else 1024
        photo.thumbnail((232, 166) if sheet else (edge, edge))
        return photo


def _render(frames: list[bytes], sheet: bool, thumbnail: bool) -> bytes:
    if sheet:
        columns = min(5, len(frames))
        size = (columns * 240, ceil(len(frames) / columns) * 204)
        output = Image.new("RGB", size, _BACKGROUND)
        draw = ImageDraw.Draw(output)
        font = ImageFont.load_default(size=18)
        for i, frame in enumerate(frames):
            photo = _decode(frame, True)
            x, y = (i % columns) * 240, (i // columns) * 204
            output.paste(photo, (x + (240 - photo.width) // 2, y + (174 - photo.height) // 2))
            draw.text((x + 120, y + 186), f"{i + 1:02}", font=font, anchor="mm", fill="white")
    else:
        output = _decode(frames[0], False, thumbnail)
    buffer = io.BytesIO()
    output.save(buffer, format="JPEG", quality=84)
    if buffer.tell() > _MAX_OUTPUT:
        raise ValueError
    return buffer.getvalue()


def _worker() -> None:
    if sys.platform.startswith("linux"):
        import resource

        for key, cap in (
            (resource.RLIMIT_CPU, 6),
            (resource.RLIMIT_AS, 512 * 1024 * 1024),
            (resource.RLIMIT_CORE, 0),
        ):
            _, hard = resource.getrlimit(key)
            bound = cap if hard == resource.RLIM_INFINITY else min(hard, cap)
            resource.setrlimit(key, (bound, bound))
    sheet = sys.argv[1] == "sheet"
    thumbnail = sys.argv[1] == "thumbnail"
    frames: list[bytes] = []
    while header := sys.stdin.buffer.read(4):
        length = int.from_bytes(header)
        if len(header) != 4 or not 0 < length <= (300_000 if sheet or thumbnail else 4_000_000):
            raise ValueError
        if len(frames) >= (25 if sheet else 1):
            raise ValueError
        frame = sys.stdin.buffer.read(length)
        if len(frame) != length:
            raise ValueError
        frames.append(frame)
    sys.stdout.buffer.write(_render(frames, sheet, thumbnail))


if __name__ == "__main__":
    _worker()
