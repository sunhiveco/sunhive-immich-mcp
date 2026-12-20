"""Immutable preview edits. Percentages avoid floating-point ambiguity in plans."""

from dataclasses import dataclass

from sunhive_immich.domain.photos import Unavailable


@dataclass(frozen=True, slots=True)
class EditRecipe:
    max_edge: int = 1024
    brightness: int = 100
    contrast: int = 100
    saturation: int = 100
    rotation: int = 0

    def __post_init__(self) -> None:
        if (
            type(self.max_edge) is not int
            or not 32 <= self.max_edge <= 1024
            or type(self.rotation) is not int
            or self.rotation not in (0, 90, 180, 270)
            or any(
                type(value) is not int or not 0 <= value <= 200
                for value in (self.brightness, self.contrast, self.saturation)
            )
        ):
            raise Unavailable
