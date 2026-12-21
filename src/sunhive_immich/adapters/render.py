"""Decode bounded, untrusted renditions in a fresh interpreter without session state."""

import asyncio
import io
import re
import struct
import subprocess
import sys
from itertools import pairwise, permutations
from math import ceil, cos, radians, sin, sqrt
from pathlib import Path

from PIL import (
    Image,
    ImageCms,
    ImageDraw,
    ImageEnhance,
    ImageFilter,
    ImageFont,
    ImageOps,
    ImageStat,
)

# A standalone child runs under -I without the checkout on sys.path. Only
# the package root adjacent to this trusted module may provide its contracts.
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.processing import COMPOSITIONS, PRESETS, Composition, EditRecipe, Grid

# The wire header carries clockwise quarter turns and a preset index.
_EDIT = struct.Struct(">HBBBBBbbbBbB4B")
_EXPORT = struct.Struct(">BHB")
_GRID = struct.Struct(">BHQ")
_MAX_PROFILE = 512_000
_BACKGROUND = "#142233"


def dimensions(data: bytes) -> tuple[int, int]:
    """Inspect the header of a locally generated JPEG, never upstream bytes."""
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG"]) as output:
            return output.size
    except (OSError, ValueError, Image.DecompressionBombError):
        raise Unavailable from None


class Renderer:
    dimensions = staticmethod(dimensions)

    def _command(self, mode: str) -> list[str]:
        return [sys.executable, "-I", str(Path(__file__).resolve()), mode]

    async def probe(self) -> bool:
        return await self._run("probe", b"") == b"ok"

    async def edit(self, jpeg: bytes, recipe: "EditRecipe") -> bytes:
        if not 0 < len(jpeg) <= PREVIEW_BYTES:
            raise Unavailable
        header = _EDIT.pack(
            recipe.max_edge,
            recipe.brightness,
            recipe.contrast,
            recipe.saturation,
            recipe.rotation // 90,
            PRESETS.index(recipe.preset),
            recipe.warmth,
            recipe.shadows,
            recipe.highlights,
            recipe.sharpness,
            recipe.straighten,
            int(recipe.mirror),
            *recipe.crop,
        )
        payload = header + len(jpeg).to_bytes(4) + jpeg
        return await self._jpeg("edit", payload)

    async def export(self, jpeg: bytes, *, webp: bool, edge: int, quality: int) -> bytes:
        header = _EXPORT.pack(webp, edge, quality)
        output = await self._run("export", header + len(jpeg).to_bytes(4) + jpeg)
        if not (
            output[:4] == b"RIFF" and output[8:12] == b"WEBP"
            if webp
            else output.startswith(b"\xff\xd8")
        ):
            raise Unavailable
        return output

    async def compose(self, jpegs: list[bytes], mode: "Composition") -> bytes:
        if (
            mode not in COMPOSITIONS
            or not 2 <= len(jpegs) <= 4
            or any(not 0 < len(j) <= PREVIEW_BYTES for j in jpegs)
        ):
            raise Unavailable
        return await self._jpeg(mode, b"".join(len(j).to_bytes(4) + j for j in jpegs))

    async def _jpeg(self, mode: str, payload: bytes) -> bytes:
        output = await self._run(mode, payload)
        if not output.startswith(b"\xff\xd8") or not output.endswith(b"\xff\xd9"):
            raise Unavailable
        return output

    async def _run(self, mode: str, payload: bytes) -> bytes:
        try:
            process = await asyncio.create_subprocess_exec(
                *self._command(mode),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={},
            )
            try:
                async with asyncio.timeout(8):
                    if process.stdin is None or process.stdout is None:
                        raise Unavailable
                    process.stdin.write(payload)
                    await process.stdin.drain()
                    process.stdin.close()
                    try:
                        await process.stdout.readexactly(PREVIEW_BYTES + 1)
                    except asyncio.IncompleteReadError as end:
                        if await process.wait() != 0 or not end.partial:
                            raise Unavailable from None
                        return end.partial
                    raise Unavailable
            finally:
                if process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    # Drain a paused pipe after killing an overproducing child.
                    if process.stdout is not None:
                        while await process.stdout.read(65536):
                            pass
                    await process.wait()
        except (TimeoutError, OSError, subprocess.SubprocessError):
            raise Unavailable from None

    def render(
        self,
        frames: list[bytes],
        *,
        sheet: bool = False,
        thumbnail: bool = False,
        grid: Grid | None = None,
    ) -> bytes:
        if grid is not None and (not sheet or not isinstance(grid, Grid)):
            raise Unavailable
        if (sheet and thumbnail) or not 1 <= len(frames) <= (50 if grid else 25 if sheet else 1):
            raise Unavailable
        limit = 300_000 if sheet or thumbnail else 4_000_000
        if any(not 0 < len(frame) <= limit for frame in frames):
            raise Unavailable
        # Only framed bytes cross the process boundary. No file paths, tokens or pickle.
        payload = b"".join(len(frame).to_bytes(4) + frame for frame in frames)
        if grid:
            payload = _GRID.pack(grid.columns, grid.tile, grid.videos) + payload
        try:
            result = subprocess.run(
                self._command(
                    "grid"
                    if grid
                    else "sheet"
                    if sheet
                    else "thumbnail"
                    if thumbnail
                    else "preview"
                ),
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
        if not (0 < len(result.stdout) <= PREVIEW_BYTES):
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


def _decode(frame: bytes, sheet: bool, thumbnail: bool = False, tile: int = 0) -> Image.Image:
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
        photo.thumbnail((tile - 8, tile - 8) if tile else (232, 166) if sheet else (edge, edge))
        return photo


def _render(frames: list[bytes], sheet: bool, thumbnail: bool, grid: Grid | None = None) -> bytes:
    if sheet:
        cols = (grid.columns or ceil(sqrt(len(frames)))) if grid else 5
        columns = min(cols, len(frames))
        width, height = (grid.tile, grid.tile + 30) if grid else (240, 204)
        size = (columns * width, ceil(len(frames) / columns) * height)
        output = Image.new("RGB", size, _BACKGROUND)
        draw = ImageDraw.Draw(output)
        font = ImageFont.load_default(size=18)
        for i, frame in enumerate(frames):
            photo = _decode(frame, True, tile=grid.tile if grid else 0)
            x, y = (i % columns) * width, (i // columns) * height
            output.paste(
                photo, (x + (width - photo.width) // 2, y + (height - 30 - photo.height) // 2)
            )
            badge = " VID" if grid and grid.videos & (1 << i) else ""
            draw.text(
                (x + width // 2, y + height - 18),
                f"{i + 1:02}{badge}",
                font=font,
                anchor="mm",
                fill="white",
            )
    else:
        output = _decode(frames[0], False, thumbnail)
    return _encode(output)


def _encode(output: Image.Image) -> bytes:
    buffer = io.BytesIO()
    output.save(buffer, format="JPEG", quality=84)
    if buffer.tell() > PREVIEW_BYTES:
        raise ValueError
    return buffer.getvalue()


def _edit(header: bytes, frame: bytes) -> bytes:
    (
        edge,
        brightness,
        contrast,
        saturation,
        turns,
        preset,
        warmth,
        shadows,
        highlights,
        sharpness,
        straighten,
        mirror,
        x1,
        y1,
        x2,
        y2,
    ) = _EDIT.unpack(header)
    if preset >= len(PRESETS) or mirror > 1:
        raise ValueError
    # The worker validates the decoded request independently using the domain rule.
    try:
        EditRecipe(
            edge,
            brightness,
            contrast,
            saturation,
            turns * 90,
            PRESETS[preset],
            warmth,
            shadows,
            highlights,
            sharpness,
            straighten,
            bool(mirror),
            (x1, y1, x2, y2),
        )
    except Unavailable:
        raise ValueError from None
    if not frame.startswith(b"\xff\xd8"):
        raise ValueError
    photo = _decode(frame, False)
    if turns:
        photo = photo.rotate(-90 * turns, expand=True)
    if mirror:
        photo = ImageOps.mirror(photo)
    if straighten:
        w, h = photo.size
        theta = radians(abs(straighten))
        factor = cos(theta) + max(w / h, h / w) * sin(theta)
        half_w, half_h = int(w / (2 * factor)), int(h / (2 * factor))
        if min(half_w, half_h) < 1:
            raise ValueError
        photo = photo.rotate(-straighten, Image.Resampling.BICUBIC).crop(
            (w // 2 - half_w, h // 2 - half_h, w // 2 + half_w, h // 2 + half_h)
        )
    w, h = photo.size
    photo = photo.crop((x1 * w // 100, y1 * h // 100, ceil(x2 * w / 100), ceil(y2 * h / 100)))
    name = PRESETS[preset]
    if name == "restore":
        photo = ImageOps.autocontrast(
            photo.filter(ImageFilter.MedianFilter(3)), cutoff=1, preserve_tone=True
        )
    elif name == "monochrome":
        photo = photo.convert("L").convert("RGB")
    elif name == "vivid":
        saturation = min(200, round(saturation * 1.2))
        contrast = min(200, round(contrast * 1.1))
    warmth = max(-100, min(100, warmth + {"warm": 35, "cool": -35}.get(name, 0)))
    if warmth or shadows or highlights:
        # Bell-shaped curves preserve black and white while targeting either end.
        palette = []
        for channel in (1, 0, -1):
            for value in range(256):
                t = value / 255
                adjustment = (
                    (shadows * (1 - t) + highlights * t + channel * warmth * 0.35) * 4 * t * (1 - t)
                )
                palette.append(max(0, min(255, round(value + adjustment))))
        photo = photo.point(palette)
    if brightness != 100:
        photo = ImageEnhance.Brightness(photo).enhance(brightness / 100)
    if contrast != 100:
        photo = ImageEnhance.Contrast(photo).enhance(contrast / 100)
    if saturation != 100:
        photo = ImageEnhance.Color(photo).enhance(saturation / 100)
    photo.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    if sharpness != 100:
        photo = ImageEnhance.Sharpness(photo).enhance(sharpness / 100)
    return _encode(photo)


def _score(left: bytes, right: bytes, width: int, height: int, dx: int, dy: int) -> float:
    """Sample normalized correlation over the overlap at a proposed translation."""
    a = b = aa = bb = ab = n = 0
    for y in range(max(0, dy), min(height, height + dy), max(1, (height - abs(dy)) // 10)):
        for x in range(dx, width, max(1, (width - dx) // 12)):
            luma = left[y * width + x]
            other = right[(y - dy) * width + x - dx]
            a += luma
            b += other
            aa += luma * luma
            bb += other * other
            ab += luma * other
            n += 1
    va, vb = n * aa - a * a, n * bb - b * b
    if n == 0 or min(va, vb) < 16 * n * n:
        return -1.0
    return (n * ab - a * b) / sqrt(va * vb)


def _match(left: bytes, right: bytes) -> tuple[float, int, int] | None:
    candidates = [
        (_score(left, right, 80, 48, x, y), x, y) for x in range(16, 65) for y in range(-3, 4)
    ]
    best = max(candidates)
    score, dx, dy = best
    if score < 0.75 or any(
        s >= score - 0.025 and (abs(x - dx) > 2 or abs(y - dy) > 2) for s, x, y in candidates
    ):
        return None
    return best


def _panorama(images: list[Image.Image], small: list[bytes]) -> Image.Image:
    edges = {}
    indices = range(len(images))
    for i, j in permutations(indices, 2):
        match = _match(small[i], small[j])
        if match is not None:
            edges[i, j] = match
    paths = sorted(
        (sum(edges[k][0] for k in pairwise(path)), path)
        for path in permutations(indices)
        if all(k in edges for k in pairwise(path))
    )
    if not paths or (len(paths) > 1 and paths[-1][0] - paths[-2][0] < 0.04):
        raise ValueError
    order = paths[-1][1]
    w, h = images[0].size
    grays = [im.convert("L").tobytes() for im in images]
    positions = [(0, 0)]
    for i, j in pairwise(order):
        _, sx, sy = edges[i, j]
        dx, dy = round(sx * w / 80), round(sy * h / 48)
        step = max(1, w // 160, h // 96)
        while True:
            score, dx, dy = max(
                (_score(grays[i], grays[j], w, h, x, y), x, y)
                for x in range(dx - 2 * step, dx + 2 * step + 1, step)
                for y in range(dy - 2 * step, dy + 2 * step + 1, step)
                if w * 0.15 <= x <= w * 0.85 and abs(y) <= h * 0.1
            )
            if step == 1:
                break
            step //= 2
        if score < 0.82:
            raise ValueError
        px, py = positions[-1]
        positions.append((px + dx, py + dy))
    top = max(y for _, y in positions)
    bottom = min(y + h for _, y in positions)
    height = bottom - top
    result = Image.new("RGB", (positions[-1][0] + w, height))
    end = 0
    for index, (x, y) in zip(order, positions, strict=True):
        tile = images[index].crop((0, top - y, w, bottom - y))
        overlap = end - x
        if overlap > 0:
            area = (x, 0, end, height)
            patch = (0, 0, overlap, height)
            before = result.crop(area)
            old = ImageStat.Stat(before.convert("L")).mean[0]
            new = ImageStat.Stat(tile.crop(patch).convert("L")).mean[0]
            tile = ImageEnhance.Brightness(tile).enhance(min(1.25, max(0.8, old / max(1, new))))
            ramp = bytes(round(255 * i / (overlap - 1)) for i in range(overlap))
            mask = Image.frombytes("L", (overlap, 1), ramp).resize((overlap, height))
            tile.paste(Image.composite(tile.crop(patch), before, mask), (0, 0))
        result.paste(tile, (x, 0))
        end = x + w
    return result


def _compose(images: list[Image.Image], mode: str) -> bytes:
    if mode == "collage":
        output = Image.new("RGB", (1024, 512 * ceil(len(images) / 2)), _BACKGROUND)
        for i, im in enumerate(images):
            im.thumbnail((504, 504), Image.Resampling.LANCZOS)
            output.paste(
                im, (512 * (i % 2) + (512 - im.width) // 2, 512 * (i // 2) + (512 - im.height) // 2)
            )
    else:
        if len({im.size for im in images}) != 1 or min(images[0].size) < 48:
            raise ValueError
        small = [im.convert("L").resize((80, 48)).tobytes() for im in images]
        if mode == "panorama":
            output = _panorama(images, small)
        elif mode == "fusion":
            if any(_score(small[0], other, 80, 48, 0, 0) < 0.92 for other in small[1:]):
                raise ValueError
            # Use darker frames for highlights, brighter frames for shadows.
            ordered = sorted(images, key=lambda im: ImageStat.Stat(im.convert("L")).mean[0])
            output = ordered[0]
            for brighter in ordered[1:]:
                mask = brighter.convert("L").filter(ImageFilter.GaussianBlur(2))
                output = Image.composite(output, brighter, mask)
        else:
            raise ValueError
    output.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    return _encode(output)


def _worker() -> None:
    if sys.platform.startswith("linux"):
        import resource
        import signal

        # Bound even a detached container if its Docker CLI is cancelled.
        signal.alarm(8)

        for key, cap in (
            (resource.RLIMIT_CPU, 6),
            (resource.RLIMIT_AS, 512 * 1024 * 1024),
            (resource.RLIMIT_CORE, 0),
        ):
            _, hard = resource.getrlimit(key)
            bound = cap if hard == resource.RLIM_INFINITY else min(hard, cap)
            resource.setrlimit(key, (bound, bound))
    mode = sys.argv[1]
    if mode == "probe":
        sample = _encode(Image.new("RGB", (2, 1)))
        if _decode(
            _edit(_EDIT.pack(32, 100, 100, 0, 1, 0, 0, 0, 0, 100, 0, 0, 0, 0, 100, 100), sample),
            False,
        ).size != (1, 2):
            raise ValueError
        sys.stdout.buffer.write(b"ok")
        return
    if mode not in ("grid", "export", "sheet", "thumbnail", "preview", "edit", *COMPOSITIONS):
        raise ValueError
    recipe = sys.stdin.buffer.read(_EDIT.size) if mode == "edit" else None
    grid = Grid(*_GRID.unpack(sys.stdin.buffer.read(_GRID.size))) if mode == "grid" else None
    export = _EXPORT.unpack(sys.stdin.buffer.read(_EXPORT.size)) if mode == "export" else None
    sheet = mode in ("sheet", "grid")
    thumbnail = sys.argv[1] == "thumbnail"
    frames: list[bytes] = []
    cap = (
        300_000
        if sheet or thumbnail
        else PREVIEW_BYTES
        if recipe is not None or mode in COMPOSITIONS
        else 4_000_000
    )
    while header := sys.stdin.buffer.read(4):
        length = int.from_bytes(header)
        if len(header) != 4 or not 0 < length <= cap:
            raise ValueError
        if len(frames) >= (50 if grid else 25 if sheet else 4 if mode in COMPOSITIONS else 1):
            raise ValueError
        frame = sys.stdin.buffer.read(length)
        if len(frame) != length:
            raise ValueError
        frames.append(frame)
    if not frames:
        raise ValueError
    if export:
        webp, edge, quality = export
        if webp > 1 or not 1 <= edge <= 1024 or not 1 <= quality <= 95:
            raise ValueError
        photo = _decode(frames[0], False)
        photo.thumbnail((edge, edge))
        buffer = io.BytesIO()
        photo.save(buffer, format="WEBP" if webp else "JPEG", quality=quality)
        output = buffer.getvalue()
        if len(output) > PREVIEW_BYTES:
            raise ValueError
    elif mode in COMPOSITIONS:
        if len(frames) < 2 or any(not f.startswith(b"\xff\xd8") for f in frames):
            raise ValueError
        output = _compose([_decode(f, False) for f in frames], mode)
    else:
        output = (
            _edit(recipe, frames[0])
            if recipe is not None
            else _render(frames, sheet, thumbnail, grid)
        )
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    _worker()
