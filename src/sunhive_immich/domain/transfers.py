"""Immutable receipts for private exports and verified remote copies."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sunhive_immich.domain.photos import Unavailable

ORIGINAL_BYTES = 32 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Export:
    file: str
    size: int
    sha256: str


@dataclass(frozen=True, slots=True)
class Copy:
    asset: UUID
    duplicate: bool
    sha256: str
    source: UUID | None
    album: UUID | None


@dataclass(frozen=True, slots=True)
class UploadResult:
    status: str
    copy: Copy | None = None


@dataclass(frozen=True, slots=True)
class VersionPublication:
    request: str
    source: UUID
    captured_at: datetime
    source_preview_sha256: str
    output_sha256: str
    album: UUID | None


@dataclass(frozen=True, slots=True)
class VersionReceipt:
    publication: VersionPublication
    derived: UUID


@dataclass(frozen=True, slots=True)
class ImportFile:
    file: str
    data: bytes = field(repr=False)
    identity: tuple[int, ...] = field(repr=False)


class Media(StrEnum):
    JPEG = "jpg"
    PNG = "png"
    WEBP = "webp"
    MP4 = "mp4"
    MOV = "mov"

    @property
    def mime(self) -> str:
        return {
            Media.JPEG: "image/jpeg",
            Media.PNG: "image/png",
            Media.WEBP: "image/webp",
            Media.MP4: "video/mp4",
            Media.MOV: "video/quicktime",
        }[self]


def identify_original(data: bytes) -> Media:
    """Conservative container signatures for opaque uploads. Never decode locally."""
    if type(data) is not bytes or not 0 < len(data) <= ORIGINAL_BYTES:
        raise Unavailable
    if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        return Media.JPEG
    if data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") and data.endswith(
        b"\x00\x00\x00\x00IEND\xaeB`\x82"
    ):
        return Media.PNG
    if (
        data[:4] == b"RIFF"
        and int.from_bytes(data[4:8], "little") == len(data) - 8
        and data[8:12] == b"WEBP"
        and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X")
    ):
        return Media.WEBP
    if data[4:8] != b"ftyp" or int.from_bytes(data[:4]) < 16:
        raise Unavailable
    brand = data[8:12]
    if brand not in (b"qt  ", b"mp41", b"mp42", b"isom", b"iso2", b"avc1"):
        raise Unavailable
    offset = 0
    seen: set[bytes] = set()
    for _ in range(256):
        size = int.from_bytes(data[offset : offset + 4])
        if size < 8 or offset + size > len(data):
            raise Unavailable
        if size > 8:
            seen.add(data[offset + 4 : offset + 8])
        offset += size
        if offset == len(data):
            if {b"moov", b"mdat"} <= seen:
                return Media.MOV if brand == b"qt  " else Media.MP4
            break
    raise Unavailable


@dataclass(frozen=True, slots=True)
class Stage:
    handle: str
    size: int
    checksum: str
    deadline: float
    data: bytes = field(default=b"", repr=False)


@dataclass(frozen=True, slots=True)
class TransferStatus:
    received: int
    expected: int
    sha256: str
    state: str = "staging"


MAX_FOLDER_ITEMS = 200
MAX_FOLDER_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class FolderFile:
    name: str
    data: bytes = field(repr=False)
