"""Immutable preview edits. Percentages avoid floating-point ambiguity in plans."""

from dataclasses import dataclass
from typing import Literal, get_args

from sunhive_immich.domain.photos import Unavailable

Preset = Literal["natural", "vivid", "monochrome", "restore", "warm", "cool"]
Composition = Literal["panorama", "collage", "fusion"]


PRESETS: tuple[Preset, ...] = get_args(Preset)
COMPOSITIONS: tuple[Composition, ...] = get_args(Composition)


@dataclass(frozen=True, slots=True)
class EditRecipe:
    max_edge: int = 1024
    brightness: int = 100
    contrast: int = 100
    saturation: int = 100
    rotation: int = 0
    preset: Preset = "natural"
    warmth: int = 0
    shadows: int = 0
    highlights: int = 0
    sharpness: int = 100
    straighten: int = 0
    mirror: bool = False
    crop: tuple[int, int, int, int] = (0, 0, 100, 100)

    def __post_init__(self) -> None:
        if (
            type(self.max_edge) is not int
            or not 32 <= self.max_edge <= 1024
            or type(self.rotation) is not int
            or self.rotation not in (0, 90, 180, 270)
            or type(self.straighten) is not int
            or not -15 <= self.straighten <= 15
            or type(self.mirror) is not bool
            or type(self.preset) is not str
            or self.preset not in PRESETS
            or any(
                type(value) is not int or not 0 <= value <= 200
                for value in (self.brightness, self.contrast, self.saturation, self.sharpness)
            )
            or any(
                type(v) is not int or not -100 <= v <= 100
                for v in (self.warmth, self.shadows, self.highlights)
            )
            or type(self.crop) is not tuple
            or len(self.crop) != 4
            or any(type(p) is not int for p in self.crop)
            or not 0 <= self.crop[0] < self.crop[2] <= 100
            or not 0 <= self.crop[1] < self.crop[3] <= 100
        ):
            raise Unavailable


@dataclass(frozen=True, slots=True)
class Grid:
    columns: int = 0
    tile: int = 200
    videos: int = 0

    def __post_init__(self) -> None:
        if (
            any(type(x) is not int for x in (self.columns, self.tile, self.videos))
            or not 0 <= self.columns <= 10
            or not 100 <= self.tile <= 400
            or not 0 <= self.videos < 2**50
        ):
            raise Unavailable
