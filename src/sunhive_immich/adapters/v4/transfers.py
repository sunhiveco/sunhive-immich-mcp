"""Immich v4 transfer wire format. Never modify or associate an existing duplicate."""

from base64 import b64encode
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from hashlib import sha1
from uuid import UUID

from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.metadata import capture
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import ORIGINAL_BYTES, Copy, Media, identify_original

_DOWNLOAD = frozenset({"asset.download", "asset.read"})
_UPLOAD = _DOWNLOAD | {"asset.upload", "album.read"}


def _wire_checksum(data: bytes) -> bytes:
    # Required by the server. Exact bytes are checked separately after downloading.
    return sha1(data, usedforsecurity=False).digest()


def _id(value: object) -> UUID:
    if type(value) is not str:
        raise Unavailable
    try:
        uid = UUID(value)
    except ValueError:
        raise Unavailable from None
    if not uid.int or str(uid) != value:
        raise Unavailable
    return uid


def _capture_time(row: dict[str, object]) -> datetime:
    value = row.get("fileCreatedAt")
    if not isinstance(value, str):
        raise Unavailable
    try:
        return capture(value).astimezone(UTC)
    except (Refused, OverflowError):
        raise Unavailable from None


class V4Transfers:
    def __init__(
        self, api: Api, *, authorize_mutation: Callable[[], Awaitable[None]] | None = None
    ):
        self._api = api
        self._authorize_mutation = authorize_mutation

    async def check_read(self, owner: UUID) -> None:
        if self._api.owner != owner:
            raise Unavailable
        await self._api.require(frozenset({"asset.read", "asset.view", "album.read"}))

    async def check_upload(self, owner: UUID, album: UUID | None) -> None:
        if self._api.owner != owner:
            raise Unavailable
        await self._api.require(_UPLOAD | {"albumAsset.create"} if album else _UPLOAD)
        if album:
            await self._api.album(album)

    async def check_download(self, owner: UUID, asset: UUID) -> str:
        if self._api.owner != owner:
            raise Unavailable
        await self._api.require(_DOWNLOAD)
        row = await self._api.asset(asset)
        token = row.get("checksum")
        if (
            row.get("visibility") != "timeline"
            or row.get("isArchived") is not False
            or row.get("isTrashed") is not False
            or row.get("type") not in ("IMAGE", "VIDEO")
            or type(token) is not str
            or len(token) != 28
        ):
            raise Unavailable
        return token

    async def _source_info(self, owner: UUID, asset: UUID) -> dict[str, object]:
        if self._api.owner != owner:
            raise Unavailable
        await self._api.require(frozenset({"asset.read"}))
        row = await self._api.asset(asset)
        if (
            row.get("visibility") != "timeline"
            or row.get("isArchived") is not False
            or row.get("isTrashed") is not False
            or row.get("type") != "IMAGE"
        ):
            raise Unavailable
        return row

    async def capture_time(self, owner: UUID, asset: UUID) -> datetime:
        return _capture_time(await self._source_info(owner, asset))

    async def download(self, asset: UUID, revision: str) -> bytes:
        if await self.check_download(self._api.owner, asset) != revision:
            raise Unavailable
        data = await self._api.download(f"assets/{asset}/original", limit=ORIGINAL_BYTES)
        if (
            not 0 < len(data) <= ORIGINAL_BYTES
            or b64encode(_wire_checksum(data)).decode() != revision
            or await self.check_download(self._api.owner, asset) != revision
        ):
            raise Unavailable
        return data

    async def _duplicate(self, data: bytes) -> UUID | None:
        check = await self._api.request(
            "POST",
            "assets/bulk-upload-check",
            body={"assets": [{"id": "item", "checksum": _wire_checksum(data).hex()}]},
        )
        rows = check.get("results") if isinstance(check, dict) else None
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise Unavailable
        row = rows[0]
        if row.get("id") != "item" or row.get("isTrashed", False) is not False:
            raise Unavailable
        if row.get("action") == "accept" and not row.get("reason") and row.get("assetId") is None:
            return None
        if row.get("action") == "reject" and row.get("reason") == "duplicate":
            return _id(row.get("assetId"))
        raise Unavailable

    async def _private_memberships(self, asset: UUID) -> set[UUID]:
        rows = await self._api.request("GET", "albums", params={"assetId": str(asset)})
        if not isinstance(rows, list) or len(rows) > 25:
            raise Unavailable
        albums: set[UUID] = set()
        for row in rows:
            if not isinstance(row, dict):
                raise Unavailable
            uid = _id(row.get("id"))
            await self._api.album(uid)
            albums.add(uid)
        return albums

    async def publish(
        self,
        data: bytes,
        source: UUID | None,
        album: UUID | None,
        *,
        original: bool = False,
        capture_time: datetime | None = None,
        client_edit: bool = False,
        source_revision: str | None = None,
    ) -> Copy:
        if (source is None) != (capture_time is None) or client_edit != (
            source_revision is not None
        ):
            raise Unavailable
        media = Media.JPEG
        if client_edit:
            if source is None or original:
                raise Unavailable
            media = identify_original(data)
            if media not in (Media.JPEG, Media.PNG, Media.WEBP):
                raise Unavailable
        elif original:
            if source is not None:
                raise Unavailable
            media = identify_original(data)
        elif not data.startswith(b"\xff\xd8") or not 0 < len(data) <= PREVIEW_BYTES:
            raise Unavailable
        await self.check_upload(self._api.owner, album)
        target = await self._duplicate(data)
        existing = target is not None
        checksum = digest(data)
        name = f"sunhive-{source or 'upload'}-{checksum}.{media.value}"
        if target is None:
            stamp = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            if source is not None:
                snapshot = await self._source_info(self._api.owner, source)
                if _capture_time(snapshot) != capture_time or (
                    source_revision is not None and snapshot.get("checksum") != source_revision
                ):
                    raise Unavailable
            if self._authorize_mutation is not None:
                await self._authorize_mutation()
            row = await self._api.request(
                "POST",
                "assets",
                data={
                    "fileCreatedAt": capture_time.isoformat() if capture_time else stamp,
                    "fileModifiedAt": stamp,
                },
                files={"assetData": (name, data, media.mime)},
            )
            if not isinstance(row, dict) or row.get("status") not in ("created", "duplicate"):
                raise Unavailable
            existing = row["status"] == "duplicate"
            target = _id(row.get("id"))
            if await self._duplicate(data) != target:
                raise Unavailable
        if existing:
            await self._private_memberships(target)
        info = await self._api.asset(target)
        if (
            info.get("type") != ("VIDEO" if media in (Media.MP4, Media.MOV) else "IMAGE")
            or (not existing and (target == source or info.get("originalFileName") != name))
            or (not existing and capture_time is not None and _capture_time(info) != capture_time)
            or await self.download(target, b64encode(_wire_checksum(data)).decode()) != data
        ):
            raise Unavailable
        if album and not existing:
            await self.check_upload(self._api.owner, album)
            if self._authorize_mutation is not None:
                await self._authorize_mutation()
            result = await self._api.request(
                "PUT", f"albums/{album}/assets", body={"ids": [str(target)]}
            )
            if (
                not isinstance(result, list)
                or len(result) != 1
                or not isinstance(result[0], dict)
                or result[0].get("id") != str(target)
                or result[0].get("success") is not True
            ):
                raise Unavailable
            if album not in await self._private_memberships(target):
                raise Unavailable
        return Copy(target, existing, checksum, source, None if existing else album)
