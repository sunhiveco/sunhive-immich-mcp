"""Explicit pilot policy. All unrecognized configuration is rejected."""

import tomllib
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError

from sunhive_immich.domain.photos import Unavailable


class Photos(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    album: UUID
    approved: frozenset[UUID] = Field(min_length=1, max_length=100)
    excluded_albums: frozenset[UUID] = frozenset()
    renderer_image: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    host: str | None = None
    port: StrictInt | None = None
    ca_file: Path | None = None
    allow_admin: StrictBool = False
    allowed_tools: frozenset[str] | None = None
    owner: UUID
    key_file: Path
    photos: Photos | None = None

    @classmethod
    def parse(cls, data: bytes) -> "Profile":
        try:
            value = cls.model_validate(tomllib.loads(data.decode()))
        except (ValidationError, ValueError):
            raise Unavailable from None
        if not value.owner.int or not value.key_file.is_absolute():
            raise Unavailable
        if value.host is None:
            if value.port is None or value.ca_file is None:
                raise Unavailable
        elif value.port is not None or value.ca_file is not None:
            raise Unavailable
        return value
