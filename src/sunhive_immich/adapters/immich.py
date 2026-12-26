"""Explicit v4 read routes. The caller supplies an origin-bound transport."""

from dataclasses import replace
from datetime import datetime
from pathlib import PurePosixPath
from typing import Annotated, TypeVar
from uuid import UUID

import httpx
from pydantic import AwareDatetime, BaseModel, Field, StrictBool, TypeAdapter, ValidationError

from sunhive_immich.adapters.v4.http import IMAGES, JSON, response_bytes
from sunhive_immich.adapters.v4_search import request
from sunhive_immich.domain.access import Access, Read
from sunhive_immich.domain.photos import Asset, Label, Page, Query, Unavailable

T = TypeVar("T")
READ_OPERATIONS = {
    "user.read": Read.ACCOUNT,
    "asset.read": Read.ASSET,
    "album.read": Read.ALBUM,
    "asset.view": Read.IMAGE,
}
PILOT = frozenset(READ_OPERATIONS)


class _Identity(BaseModel):
    id: UUID


class _User(_Identity):
    isAdmin: StrictBool


class _Tag(_Identity):
    name: str = Field(max_length=256)


class _Person(_Identity):
    name: str | None = Field(max_length=256)
    isHidden: StrictBool
    sharedBy: list[object]


class _Album(_Identity):
    albumName: str = Field(max_length=256)
    shared: StrictBool
    hasSharedLink: StrictBool


class _Exif(BaseModel):
    state: str | None = None
    city: str | None = None
    country: str | None = None
    make: str | None = None
    model: str | None = None
    lensModel: str | None = None
    rating: int | None = None
    fileSizeInByte: int | None = None


class _Row(_Identity):
    ownerId: UUID
    createdAt: AwareDatetime | None = None
    width: int | None = None
    height: int | None = None
    fileCreatedAt: datetime
    type: str
    visibility: str
    isArchived: StrictBool
    isTrashed: StrictBool
    isOffline: StrictBool
    isFavorite: StrictBool
    people: list[_Person] | None = None
    tags: list[_Tag] | None = None
    stack: _Identity | None = None
    duplicateId: UUID | None = None
    livePhotoVideoId: UUID | None = None
    libraryId: UUID | None = None
    originalFileName: str | None = None
    originalPath: str | None = None
    exifInfo: _Exif | None = None

    def asset(self) -> Asset:
        ex = self.exifInfo or _Exif()
        folder = PurePosixPath(self.originalPath).parent.name if self.originalPath else None
        return Asset(
            self.id,
            self.ownerId,
            self.fileCreatedAt,
            self.type,
            self.visibility,
            self.isArchived,
            self.isTrashed,
            self.isOffline,
            self.isFavorite,
            people=tuple(
                Label(p.id, p.name)
                for p in self.people or []
                if p.name and not p.isHidden and not p.sharedBy
            ),
            tags=tuple(Label(t.id, t.name) for t in self.tags or []),
            stack=self.stack.id if self.stack else None,
            duplicate=self.duplicateId,
            live_photo=self.livePhotoVideoId,
            library=self.libraryId,
            folder=folder,
            extension=PurePosixPath(self.originalFileName or "").suffix.casefold(),
            size=ex.fileSizeInByte,
            city=ex.city,
            state=ex.state,
            uploaded=self.createdAt,
            width=self.width,
            height=self.height,
            directory=str(PurePosixPath(self.originalPath).parent) if self.originalPath else None,
            country=ex.country,
            make=ex.make,
            model=ex.model,
            lens=ex.lensModel,
            rating=ex.rating,
        )


class _Results(BaseModel):
    items: list[_Row] = Field(max_length=100)
    nextCursor: str | None = Field(min_length=1, max_length=4096)


class _Envelope(BaseModel):
    assets: _Results


class _Version(BaseModel):
    major: int = Field(strict=True)
    minor: int | None = Field(default=None, strict=True)
    patch: int | None = Field(default=None, strict=True)


class _Permissions(BaseModel):
    id: UUID | None = None
    permissions: list[
        Annotated[
            str,
            Field(
                max_length=128, pattern=r"^(all|maintenance|[a-zA-Z][a-zA-Z0-9]*[.][a-zA-Z0-9.]+)$"
            ),
        ]
    ] = Field(max_length=512)
    createdAt: AwareDatetime | None = None
    updatedAt: AwareDatetime | None = None


class Immich:
    def __init__(self, client: httpx.AsyncClient, *, allow_admin: bool = False) -> None:
        self._allow_admin = allow_admin is True
        self.client = client

    async def _read(
        self,
        path: str,
        *,
        body: dict[str, object] | None = None,
        image: bool = False,
        limit: int = 512_000,
    ) -> bytes:
        return await response_bytes(
            self.client,
            "POST" if body else "GET",
            path,
            json=body,
            limit=limit,
            types=IMAGES if image else JSON,
        )

    async def _get(self, path: str, model: type[T], body: dict[str, object] | None = None) -> T:
        try:
            return TypeAdapter(model).validate_json(await self._read(path, body=body))
        except ValidationError:
            raise Unavailable from None

    async def check(self) -> None:
        await self.server_version()

    async def server_version(self) -> str:
        version = await self._get("server/version", _Version)
        if version.major != 4:
            raise Unavailable
        if version.minor is None or version.patch is None:
            return str(version.major)
        return f"{version.major}.{version.minor}.{version.patch}"

    async def principal(self) -> UUID:
        owner, _ = await self.identity()
        return owner

    async def _authorized_user(self) -> _User:
        user = await self._get("users/me", _User)
        if user.isAdmin and not self._allow_admin:
            raise Unavailable
        return user

    async def identity(self) -> tuple[UUID, bool]:
        key = await self._get("api-keys/me", _Permissions)
        if frozenset(key.permissions) != PILOT:
            raise Unavailable
        user = await self._authorized_user()
        return user.id, user.isAdmin

    async def access(self) -> Access:
        """Map only known v4 read scopes. Never infer access from account role."""
        _, account = await self.account_access()
        return replace(account, features=await self.features())

    async def account_access(self) -> tuple[str, Access]:
        """Verify the account and grants on the identity-only transport."""
        version = await self.server_version()
        key = await self._get("api-keys/me", _Permissions)
        grants = frozenset(key.permissions)
        if key.id is None or not key.id.int or "all" in grants or "user.read" not in grants:
            raise Unavailable
        user = await self._authorized_user()
        return version, Access(
            user.id,
            user.isAdmin,
            frozenset(op for grant, op in READ_OPERATIONS.items() if grant in grants),
            frozenset(),
            (key.id, grants, str(key.updatedAt)),
        )

    async def auth_whoami(self, expected_owner: UUID) -> dict[str, object]:
        """Inspect scope without granting or caching authorization."""
        await self.check()
        key = await self._get("api-keys/me", _Permissions)
        grants = frozenset(key.permissions)
        unrestricted = "all" in grants
        matches: bool | None = None
        admin: bool | None = None
        if unrestricted or "user.read" in grants:
            user = await self._get("users/me", _User)
            matches = user.id == expected_owner
            admin = user.isAdmin
        return {
            "version_major": 4,
            "expected_account": matches,
            "administrator": admin,
            "admin_opt_in": self._allow_admin,
            "key_created_at": key.createdAt.isoformat() if key.createdAt else None,
            "key_updated_at": key.updatedAt.isoformat() if key.updatedAt else None,
            "permissions": sorted(grants),
            "permission_count": len(grants),
            "all_permissions": unrestricted,
            "missing_permissions": [] if unrestricted else sorted(PILOT - grants),
            "extra_permissions": sorted(grants - PILOT),
            "pilot_eligible": grants == PILOT
            and matches is True
            and (admin is False or self._allow_admin),
            "media_access": False,
        }

    async def features(self) -> frozenset[str]:
        data = await self._get("server/features", dict[str, StrictBool])
        return frozenset(
            k for k in ("smartSearch", "search", "ocr", "facialRecognition") if data.get(k)
        )

    async def albums(self, asset_id: UUID) -> tuple[Label, ...] | None:
        memberships = await self._get(f"albums?assetId={asset_id}", list[_Album])
        # v4's assetId path omits shared links. Explicitly verify every membership
        # against the owned, non-shared query before releasing names or assets.
        allowed = []
        for album in memberships:
            if album.shared or album.hasSharedLink:
                return None
            rows = await self._get(
                f"albums?id={album.id}&isOwned=true&isShared=false", list[_Album]
            )
            if len(rows) != 1 or rows[0].id != album.id or rows[0].shared or rows[0].hasSharedLink:
                return None
            allowed.append(Label(album.id, rows[0].albumName))
        return tuple(allowed)

    async def search(self, query: Query, cursor: str | None) -> Page:
        endpoint, body = request(query, cursor)
        if query.random:
            rows = await self._get(endpoint, list[_Row], body)
            token = None
        else:
            result = (await self._get(endpoint, _Envelope, body)).assets
            rows, token = result.items, result.nextCursor
        if len(rows) > query.limit or len({r.id for r in rows}) != len(rows):
            raise Unavailable
        return Page(tuple(r.asset() for r in rows), token)

    async def lookup(self, asset_id: UUID) -> Asset:
        return (await self._get(f"assets/{asset_id}", _Row)).asset()

    async def rendition(self, asset_id: UUID, *, preview: bool) -> bytes:
        size = "preview" if preview else "thumbnail"
        return await self._read(
            f"assets/{asset_id}/thumbnail?size={size}",
            image=True,
            limit=4_000_000 if preview else 300_000,
        )
