"""Offline v4 contract only. No write transport is linked into the read application."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool


class AssetPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    isFavorite: StrictBool = False
    rating: Literal[-1, 1, 2, 3, 4, 5] | None = None

    def fields(self) -> dict[str, object]:
        return self.model_dump(exclude_unset=True)
