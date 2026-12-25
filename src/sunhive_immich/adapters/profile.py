"""Explicit pilot policy. All unrecognized configuration is rejected."""

import tomllib
from pathlib import Path
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError

from sunhive_immich.domain.operations import MAX_METADATA_BATCH
from sunhive_immich.domain.photos import Unavailable

ImageID = Annotated[str, Field(pattern=r"^sha256:[a-f0-9]{64}$")]


class Photos(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    album: UUID
    approved: frozenset[UUID] = Field(min_length=1, max_length=100)
    excluded_albums: frozenset[UUID] = frozenset()
    renderer_image: ImageID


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


class PrefixProfile(Profile):
    """Explicit read-only alternative with mandatory positive album prefixes."""

    prefixes: tuple[Annotated[str, Field(min_length=1, max_length=128)], ...] = Field(
        min_length=1, max_length=32
    )
    include_unfiled: StrictBool = False
    renderer_image: ImageID

    @classmethod
    def parse(cls, data: bytes) -> "PrefixProfile":
        value = super().parse(data)
        if (
            not isinstance(value, cls)
            or value.photos is not None
            or any(p.strip() != p or not p.isprintable() or p == "*" for p in value.prefixes)
        ):
            raise Unavailable
        return value


class WriterSettings(BaseModel):
    """An explicit account-wide opt-in. Cannot be combined with the album pilot."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    owned_library: StrictBool
    renderer_image: ImageID
    actions: frozenset[str] = frozenset()
    face_thumbnails: StrictBool = False
    hidden_people: StrictBool = False
    batch_limit: StrictInt = Field(default=25, ge=2, le=MAX_METADATA_BATCH)
    private_metadata: StrictBool = False
    archive_search: StrictBool = False
    hidden_search: StrictBool = False
    full_folders: StrictBool = False
    durable_staging: StrictBool = False
    import_hosts: frozenset[str] = frozenset()
    attachment_host: str | None = None
    attachment_path_prefix: str | None = None
    link_receipts: Path | None = None
    share_prefix: Annotated[str, Field(min_length=1, max_length=128)] | None = None
    uploads: StrictBool = False
    originals: StrictBool = False
    downloads: StrictBool = False
    directory: Path | None = None
    album: UUID | None = None


class WriterProfile(Profile):
    writer: WriterSettings

    @classmethod
    def parse(cls, data: bytes) -> "WriterProfile":
        value = super().parse(data)
        if (
            not isinstance(value, cls)
            or value.photos is not None
            or value.allowed_tools is not None
        ):
            raise Unavailable
        policy = value.writer
        if (
            ("share_create" in policy.actions and "share_revoke" not in policy.actions)
            or not policy.owned_library
            or (
                (
                    policy.originals
                    or policy.durable_staging
                    or policy.import_hosts
                    or policy.attachment_host is not None
                )
                and not policy.uploads
            )
            or ((policy.attachment_host is None) != (policy.attachment_path_prefix is None))
            or (policy.link_receipts is not None and not policy.link_receipts.is_absolute())
            or (
                policy.share_prefix is not None
                and (
                    policy.share_prefix != policy.share_prefix.strip()
                    or not policy.share_prefix.isprintable()
                )
            )
            or not (policy.actions or policy.uploads or policy.downloads)
            or ((policy.uploads or policy.downloads) != (policy.directory is not None))
            or (policy.directory is not None and not policy.directory.is_absolute())
            or (policy.album is not None and (not policy.uploads or not policy.album.int))
        ):
            raise Unavailable
        return value
