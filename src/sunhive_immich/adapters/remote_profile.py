"""Private launch configuration for the opt-in remote browse listener."""

import tomllib
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError

from sunhive_immich.domain.photos import Unavailable

Identifier = Annotated[str, Field(min_length=1, max_length=512)]


class RemotePrincipal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    subject: Identifier
    client_id: Identifier
    profile: Path
    writer: StrictBool = False


class RemoteSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    resource: str
    issuer: str
    introspection_endpoint: str
    introspection_client_id: Identifier
    introspection_secret_file: Path
    tls_cert_file: Path
    tls_key_file: Path
    port: StrictInt = Field(default=8766, ge=1024, le=65535)
    allowed_origins: frozenset[str] = frozenset()
    principals: tuple[RemotePrincipal, ...] = Field(min_length=1, max_length=8)

    @classmethod
    def parse(cls, data: bytes) -> "RemoteSettings":
        try:
            settings = cls.model_validate(tomllib.loads(data.decode()))
        except (ValidationError, ValueError):
            raise Unavailable from None
        if (
            len({(x.subject, x.client_id) for x in settings.principals}) != len(settings.principals)
            or any(
                marker.strip() != marker or not marker.isprintable()
                for marker in (
                    settings.introspection_client_id,
                    *(key for x in settings.principals for key in (x.subject, x.client_id)),
                )
            )
            or not all(
                path.is_absolute()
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
