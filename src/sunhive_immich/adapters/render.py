import io
from math import ceil

from PIL import Image, ImageDraw, ImageFont, ImageOps

from sunhive_immich.domain.photos import Unavailable


class Renderer:
    def render(self, frames: list[bytes], *, sheet: bool) -> bytes:
        if not 1 <= len(frames) <= (25 if sheet else 1):
            raise Unavailable
        columns = min(5, len(frames))
        output = Image.new("RGB", (columns * 240, ceil(len(frames) / columns) * 204), "#142233")
        draw = ImageDraw.Draw(output)
        font = ImageFont.load_default(size=18)
        for i, frame in enumerate(frames):
            try:
                with Image.open(io.BytesIO(frame), formats=["JPEG", "PNG", "WEBP"]) as src:
                    edge = 512 if sheet else 2048
                    if max(src.size) > edge or getattr(src, "n_frames", 1) != 1:
                        raise Unavailable
                    photo = ImageOps.exif_transpose(src).convert("RGB")
                    photo.thumbnail((232, 166) if sheet else (1024, 1024))
            except (ValueError, OSError, Image.DecompressionBombError):
                raise Unavailable from None
            if sheet:
                x, y = (i % columns) * 240, (i // columns) * 204
                output.paste(photo, (x + (240 - photo.width) // 2, y + (174 - photo.height) // 2))
                draw.text((x + 120, y + 186), f"{i + 1:02}", font=font, anchor="mm", fill="white")
            else:
                output = Image.new("RGB", photo.size)
                output.paste(photo)
        buffer = io.BytesIO()
        output.save(buffer, format="JPEG", quality=84)
        return buffer.getvalue()
