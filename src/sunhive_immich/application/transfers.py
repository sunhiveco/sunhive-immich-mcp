"""Bounded session staging. No caller paths or remote fetches."""

from collections.abc import Callable
from dataclasses import dataclass, field
from secrets import token_urlsafe
from time import monotonic

from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.limits import CHUNK_BYTES, PREVIEW_BYTES
from sunhive_immich.domain.photos import Unavailable


@dataclass(frozen=True, slots=True)
class Chunk:
    sha256: str
    size: int
    data: bytes = field(repr=False)
    next_offset: int | None


def chunk(data: bytes, offset: int) -> Chunk:
    if not 0 <= offset < len(data):
        raise Unavailable
    end = min(offset + CHUNK_BYTES, len(data))
    return Chunk(digest(data), len(data), data[offset:end], end if end < len(data) else None)


@dataclass(frozen=True, slots=True)
class TransferStatus:
    received: int
    expected: int
    sha256: str


@dataclass
class Upload:
    size: int
    checksum: str
    deadline: float
    data: bytearray = field(default_factory=bytearray, repr=False)


class Transfers:
    def __init__(self, clock: Callable[[], float] = monotonic):
        self.clock = clock
        self.pending: dict[str, Upload] = {}

    def _purge(self) -> None:
        now = self.clock()
        self.pending = {k: v for k, v in self.pending.items() if v.deadline > now}

    def begin(self, size: int, checksum: str) -> str:
        self._purge()
        if (
            not 1 <= size <= PREVIEW_BYTES
            or len(checksum) != 64
            or any(x not in "0123456789abcdef" for x in checksum)
        ):
            raise Unavailable
        for key, item in self.pending.items():
            if (item.size, item.checksum) == (size, checksum):
                return key
        if len(self.pending) >= 4:
            raise Unavailable
        key = token_urlsafe(18)
        self.pending[key] = Upload(size, checksum, self.clock() + 300)
        return key

    def _get(self, key: str) -> Upload:
        self._purge()
        if key not in self.pending:
            raise Unavailable
        return self.pending[key]

    def status(self, key: str) -> TransferStatus:
        item = self._get(key)
        return TransferStatus(len(item.data), item.size, item.checksum)

    def append(self, key: str, offset: int, payload: bytes) -> TransferStatus:
        item = self._get(key)
        end = offset + len(payload)
        if (
            not 0 < len(payload) <= CHUNK_BYTES
            or offset < 0
            or offset > len(item.data)
            or end > item.size
        ):
            raise Unavailable
        if offset == len(item.data):
            item.data.extend(payload)
        elif item.data[offset:end] != payload:
            raise Unavailable
        return self.status(key)

    def finish(self, key: str) -> bytes:
        item = self._get(key)
        if len(item.data) != item.size:
            raise Unavailable
        data = bytes(self.pending.pop(key).data)
        if digest(data) != item.checksum:
            raise Unavailable
        return data

    def cancel(self, key: str) -> int:
        item = self._get(key)
        del self.pending[key]
        return len(item.data)


def gallery(selections: list[tuple[int, bytes]], *, generated: bool = True) -> bytes:
    """Stable ZIP content for paged demo downloads. No host paths or raw metadata."""
    import io
    import json
    from zipfile import ZipFile, ZipInfo

    if not 1 <= len(selections) <= 4 or len({n for n, _ in selections}) != len(selections):
        raise Unavailable
    output = io.BytesIO()
    names: dict[str, str] = {}
    rows = []
    with ZipFile(output, "w") as bundle:
        for number, picture in selections:
            if not 1 <= number <= 25 or not 0 < len(picture) <= PREVIEW_BYTES:
                raise Unavailable
            checksum = digest(picture)
            if checksum not in names:
                names[checksum] = f"photo-{number:02}.jpg"
                bundle.writestr(ZipInfo(names[checksum]), picture)
            rows.append(
                {
                    "number": number,
                    "file": names[checksum],
                    "size": len(picture),
                    "sha256": checksum,
                }
            )
        bundle.writestr(
            ZipInfo("manifest.json"),
            json.dumps(
                {
                    "source": "synthetic previews" if generated else "authorized previews",
                    "items": rows,
                },
                sort_keys=True,
            ),
        )
    return output.getvalue()
