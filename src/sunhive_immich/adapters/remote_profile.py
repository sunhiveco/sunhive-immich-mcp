"""Private launch configuration for the opt-in remote browse listener."""

import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError

from sunhive_immich.domain.accounts import MAX_REMOTE_PRINCIPALS
from sunhive_immich.domain.photos import Unavailable

Identifier = Annotated[str, Field(min_length=1, max_length=512)]
RemoteGroup = Literal["albums", "assets", "metadata"]

REMOTE_ACTIONS: dict[str, frozenset[str]] = {
    "albums": frozenset(
        {
            "album_create",
            "album_update",
            "album_rename",
            "album_description",
            "album_sort",
            "album_cover",
            "album_add",
            "album_remove",
            "album_delete",
        }
    ),
    "assets": frozenset({"archive", "unarchive", "trash", "restore", "stack", "unstack"}),
    "metadata": frozenset(
        {
            "caption",
            "append_caption",
            "favorite",
            "rating",
            "capture_time",
            "timezone",
            "location",
            "tag",
            "untag",
        }
    ),
}


class RemotePrincipal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    subject: Identifier
    client_id: Identifier
    profile: Path
    writer: StrictBool = False
    groups: frozenset[RemoteGroup] = frozenset()


class ManagedSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    admin_config: Path
    workspace: Path
    renderer_image: Annotated[str, Field(pattern=r"^sha256:[a-f0-9]{64}$")]
    attachment_host: str | None = None
    attachment_path_prefix: str | None = None


class StandaloneSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    cimd_clients: frozenset[Identifier] = Field(default=frozenset(), max_length=16)
    public_clients: dict[Identifier, frozenset[Identifier]] = Field(
        default_factory=dict, max_length=16
    )


class RemoteSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    resource: str
    issuer: str
    standalone: StandaloneSettings | None = None
    introspection_endpoint: str | None = None
    introspection_client_id: Identifier | None = None
    introspection_secret_file: Path | None = None
    tls_cert_file: Path
    tls_key_file: Path
    port: StrictInt = Field(default=8766, ge=1024, le=65535)
    allowed_origins: frozenset[str] = frozenset()
    principals: tuple[RemotePrincipal, ...] = Field(default=(), max_length=MAX_REMOTE_PRINCIPALS)
    managed: ManagedSettings | None = None

    @classmethod
    def parse(cls, data: bytes) -> "RemoteSettings":
        try:
            settings = cls.model_validate(tomllib.loads(data.decode()))
        except (ValidationError, ValueError):
            raise Unavailable from None
        external = (
            settings.introspection_endpoint,
            settings.introspection_client_id,
            settings.introspection_secret_file,
        )
        standalone = settings.standalone
        if (
            (
                not all(external)
                if standalone is None
                else any(external)
                or settings.managed is None
                or bool(settings.principals)
                or settings.resource != settings.issuer + "/mcp"
                or not (standalone.cimd_clients or standalone.public_clients)
            )
            or (not settings.principals and settings.managed is None)
            or (
                settings.managed is not None
                and (
                    not settings.managed.admin_config.is_absolute()
                    or not settings.managed.workspace.is_absolute()
                    or (
                        (settings.managed.attachment_host is None)
                        != (settings.managed.attachment_path_prefix is None)
                    )
                )
            )
            or len({(x.subject, x.client_id) for x in settings.principals})
            != len(settings.principals)
            or any(x.groups and not x.writer for x in settings.principals)
            or any(
                marker is not None and (marker.strip() != marker or not marker.isprintable())
                for marker in (
                    settings.introspection_client_id,
                    *(key for x in settings.principals for key in (x.subject, x.client_id)),
                )
            )
            or not all(
                path is None or path.is_absolute()
                for path in (
                    settings.introspection_secret_file,
                    settings.tls_cert_file,
                    settings.tls_key_file,
                    *(x.profile for x in settings.principals),
                )
            )
        ):
            raise Unavailable
        return settings
