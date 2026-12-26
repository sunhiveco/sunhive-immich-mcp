"""The operator pins the account, key revision and explicit permissions for the session."""

import json
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

import httpx

from sunhive_immich.adapters.v4.http import IMAGES, JSON, response_bytes
from sunhive_immich.domain.access import Access
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Unavailable


class Api:
    def __init__(
        self,
        client: httpx.AsyncClient,
        owner: UUID,
        access: Callable[[], Awaitable[Access]],
        expected: Access,
        *,
        allow_admin: bool = False,
        authorize_management: Callable[[], Awaitable[None]] | None = None,
    ):
        if (
            expected.owner != owner
            or (expected.admin and allow_admin is not True)
            or not owner.int
            or "all" in expected.revision[1]
        ):
            raise Unavailable
        self.owner = owner
        self._client = client
        self._access = access
        self._expected = expected
        self._revoked = False
        self._authorize_management = authorize_management

    async def authorize_management(self) -> None:
        """Recheck the remote grant at the reviewed album/metadata dispatch boundary."""
        if self._authorize_management is not None:
            try:
                await self._authorize_management()
            except Unavailable:
                raise Refused from None

    @property
    def admin(self) -> bool:
        return self._expected.admin

    @property
    def scopes(self) -> frozenset[str]:
        return self._expected.revision[1]

    async def require(self, grants: frozenset[str]) -> None:
        if self._revoked or not grants <= self.scopes:
            raise Unavailable
        try:
            if await self._access() != self._expected:
                raise Unavailable
        except BaseException:
            self._revoked = True
            raise

    async def request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        data: dict[str, str] | None = None,
        limit: int = 2_000_000,
    ) -> Any:
        if self._revoked:
            raise Unavailable
        raw = await response_bytes(
            self._client,
            method,
            path,
            limit=limit,
            types=JSON,
            statuses=(200, 201, 202, 204),
            json=body,
            params=params,
            files=files,
            data=data,
        )
        try:
            return json.loads(raw) if raw else None
        except (ValueError, RecursionError):
            raise Unavailable from None

    async def download(self, path: str, *, limit: int) -> bytes:
        if self._revoked:
            raise Unavailable
        return await response_bytes(
            self._client,
            "GET",
            path,
            limit=limit,
            types=IMAGES
            | {
                "application/octet-stream",
                "image/heic",
                "image/avif",
                "image/tiff",
                "video/mp4",
                "video/quicktime",
                "video/webm",
            },
        )

    async def asset(self, uid: UUID, *, trashed: bool = False) -> dict[str, Any]:
        row = await self.request("GET", f"assets/{uid}")
        if (
            not isinstance(row, dict)
            or row.get("ownerId") != str(self.owner)
            or row.get("id") != str(uid)
            or row.get("type") not in ("IMAGE", "VIDEO")
            or row.get("isTrashed") is not trashed
            or row.get("isOffline") is not False
            or row.get("visibility") not in ("timeline", "archive")
        ):
            raise Unavailable
        return row

    def private_album(self, row: object) -> bool:
        if (
            not isinstance(row, dict)
            or row.get("shared") is not False
            or row.get("hasSharedLink") is not False
        ):
            return False
        users = row.get("albumUsers")
        return (
            isinstance(users, list)
            and len(users) == 1
            and isinstance(users[0], dict)
            and users[0].get("role") == "owner"
            and isinstance(users[0].get("user"), dict)
            and users[0]["user"].get("id") == str(self.owner)
        )

    async def album(self, uid: UUID) -> dict[str, Any]:
        row = await self.request("GET", f"albums/{uid}")
        if not isinstance(row, dict) or row.get("id") != str(uid) or not self.private_album(row):
            raise Unavailable
        return row
