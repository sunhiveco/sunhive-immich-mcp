"""Comparisons and explainable recommendations over authorized SDR thumbnails."""

from dataclasses import dataclass
from datetime import date, timedelta
from math import sqrt

from sunhive_immich.domain.photos import Asset, Unavailable


@dataclass(frozen=True)
class Sample:
    digest: bytes
    rgb: bytes
    sharpness: float
    brightness: float
    clipped: float

    @classmethod
    def measure(cls, digest: bytes, rgb: bytes, gray: bytes) -> "Sample":
        if len(digest) != 32 or len(rgb) != 8 * 8 * 3 or len(gray) != 64 * 64:
            raise Unavailable
        # RMS of a four-neighbor Laplacian, omitting the one-pixel border.
        energy = sum(
            (4 * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - 64] - gray[i + 64]) ** 2
            for i in range(64, 63 * 64)
            if 0 < i % 64 < 63
        )
        return cls(
            digest,
            rgb,
            round(sqrt(energy) / 62, 2),
            round(sum(gray) / len(gray), 2),
            round(sum(p <= 4 or p >= 251 for p in gray) / len(gray), 4),
        )

    def distance(self, other: "Sample") -> float:
        return sqrt(
            sum((a - b) ** 2 for a, b in zip(self.rgb, other.rgb, strict=True)) / len(self.rgb)
        )

    def similar(self, other: "Sample") -> bool:
        return self.digest == other.digest or self.distance(other) <= 8


@dataclass(frozen=True)
class Frame:
    number: int
    asset: Asset
    sample: Sample

    def score(self) -> float:
        # Subjective weights, deliberately separate from measurements.
        return (
            20 * self.asset.favorite
            + 4 * (self.asset.rating or 0)
            + min(20, self.sample.sharpness)
            - 25 * self.sample.clipped
            - abs(self.sample.brightness - 128) / 16
        )


def highlights(frames: list[Frame], limit: int) -> list[tuple[Frame, list[str]]]:
    """Greedy balanced selection. Resolve ties by original sheet order."""
    if not 1 <= limit <= 25:
        raise Unavailable
    picks: list[tuple[Frame, list[str]]] = []
    remaining = list(frames)
    while remaining and len(picks) < limit:
        days = {f.asset.taken.date() for f, _ in picks}
        cities = {f.asset.city for f, _ in picks}

        def rank(
            frame: Frame, dates: set[date] = days, places: set[str | None] = cities
        ) -> tuple[float, int]:
            return (
                frame.score()
                + 10 * (frame.asset.taken.date() not in dates)
                + 10 * (frame.asset.city is not None and frame.asset.city not in places),
                -frame.number,
            )

        best = max(remaining, key=rank)
        reasons = [f"Base score {best.score():.2f}"]
        if best.asset.favorite:
            reasons.append("Favorite")
        if best.asset.rating is not None:
            reasons.append(f"Rating {best.asset.rating}")
        if best.asset.taken.date() not in days:
            reasons.append("Adds a capture date")
        if best.asset.city and best.asset.city not in cities:
            reasons.append("Adds a city")
        picks.append((best, reasons))
        remaining = [f for f in remaining if not best.sample.similar(f.sample)]
    return picks


def events(items: list[Asset], gap_hours: int) -> list[list[int]]:
    if not 1 <= gap_hours <= 168 or any(a.taken.utcoffset() is None for a in items):
        raise Unavailable
    groups: list[list[int]] = []
    previous = None
    for number, asset in sorted(enumerate(items, 1), key=lambda pair: pair[1].taken):
        if previous is None or asset.taken - previous > timedelta(hours=gap_hours):
            groups.append([])
        groups[-1].append(number)
        previous = asset.taken
    return groups
