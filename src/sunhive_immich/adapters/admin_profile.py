"""Private launch settings for the operator process and shared account repository."""

import tomllib
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError

from sunhive_immich.domain.photos import Unavailable


class AdminSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    accounts_directory: Path
    issuer: str
    password_file: Path
    web_directory: Path
    allowed_hosts: frozenset[Annotated[str, Field(min_length=1, max_length=253)]] = Field(
        min_length=1, max_length=16
    )
    local_users: StrictBool = False
    origin: str = "http://127.0.0.1:8767"
    path_prefix: Literal["", "/admin"] = ""
    port: StrictInt = Field(default=8767, ge=1024, le=65535)

    @classmethod
    def parse(cls, data: bytes) -> "AdminSettings":
        try:
            settings = cls.model_validate(tomllib.loads(data.decode()))
        except (ValidationError, ValueError):
            raise Unavailable from None
        if not all(
            path.is_absolute()
            for path in (
                settings.accounts_directory,
                settings.password_file,
                settings.web_directory,
            )
        ):
            raise Unavailable
        try:
            issuer = urlsplit(settings.issuer)
        except ValueError:
            raise Unavailable from None
        if (
            issuer.scheme != "https"
            or not issuer.hostname
            or issuer.username is not None
            or issuer.query
            or issuer.fragment
            or (settings.local_users and settings.issuer != f"https://{issuer.netloc}")
            or not settings.issuer.isascii()
            or any(char.isspace() for char in settings.issuer)
        ):
            raise Unavailable
        if (settings.path_prefix and not settings.origin.startswith("https://")) or (
            settings.origin.startswith("http://")
            and settings.origin != f"http://127.0.0.1:{settings.port}"
        ):
            raise Unavailable
        return settings
