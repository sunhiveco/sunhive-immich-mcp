"""Bounded session staging. No caller paths or remote fetches."""

from collections.abc import Callable
from dataclasses import dataclass, field
from secrets import token_urlsafe
from time import monotonic, time

from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.limits import CHUNK_BYTES, PREVIEW_BYTES
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import ORIGINAL_BYTES, Stage, TransferStatus, identify_original
from sunhive_immich.ports.transfers import StagingJournal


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


@dataclass
class Upload:
    size: int
    checksum: str
    deadline: float
    data: bytearray = field(default_factory=bytearray, repr=False)


class Transfers:
    def __init__(
        self,
        clock: Callable[[], float] | None = None,
        *,
        journal: StagingJournal | None = None,
        originals: bool = False,
    ):
        self.clock = clock or (time if journal else monotonic)
        self._journal = journal
        self.originals = originals
        self.maximum = ORIGINAL_BYTES if originals else PREVIEW_BYTES
        self.pending: dict[str, Upload] = {}
        if journal:
            for stage in journal.pending(self.clock()):
                if stage.size > self.maximum:
                    raise Unavailable
                self.pending[stage.handle] = Upload(
                    stage.size, stage.checksum, stage.deadline, bytearray(stage.data)
                )

    def _purge(self) -> None:
        now = self.clock()
        self.pending = {k: v for k, v in self.pending.items() if v.deadline > now}

    def begin(self, size: int, checksum: str) -> str:
        self._purge()
        if (
            type(size) is not int
            or not 1 <= size <= self.maximum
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
        deadline = self.clock() + (86400 if self._journal else 300)
        if self._journal:
            self._journal.reserve(Stage(key, size, checksum, deadline), self.clock())
        self.pending[key] = Upload(size, checksum, deadline)
        return key

    def _get(self, key: str) -> Upload:
        self._purge()
        if key not in self.pending:
            raise Unavailable
        return self.pending[key]

    def status(self, key: str) -> TransferStatus:
        if self._journal:
            return self._journal.status(key, self.clock())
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
            if self._journal:
                self._journal.append(key, offset, payload)
            item.data.extend(payload)
        elif item.data[offset:end] != payload:
            raise Unavailable
        return self.status(key)

    def finish(self, key: str) -> bytes:
        item = self._get(key)
        if len(item.data) != item.size:
            raise Unavailable
        if self._journal:
            self._journal.mark(key, "uncertain")
        data = bytes(self.pending.pop(key).data)
        if digest(data) != item.checksum:
            self.record(key, "invalid")
            raise Unavailable
        return data

    def record(self, key: str, state: str) -> None:
        if self._journal and state != "uncertain":
            self._journal.mark(key, state)

    def cancel(self, key: str) -> int:
        item = self._get(key)
        self.record(key, "cancelled")
        del self.pending[key]
        return len(item.data)


def validate_template(template: str) -> None:
    import re

    # Fixed placeholders, never a general format string or path.
    if (
        len(template) > 48
        or template.count("{number}") != 1
        or template.count("{sha256}") > 1
        or not re.fullmatch(
            r"[A-Za-z0-9_-]+", template.replace("{number}", "n").replace("{sha256}", "h")
        )
    ):
        raise Unavailable


def gallery(
    selections: list[tuple[int, bytes]],
    *,
    generated: bool = True,
    webp: bool = False,
    originals: bool = False,
    template: str = "photo-{number}",
) -> bytes:
    """Stable ZIP content for paged demo downloads. No host paths or raw metadata."""
    import io
    import json
    from zipfile import ZipFile, ZipInfo

    if not 1 <= len(selections) <= 4 or len({n for n, _ in selections}) != len(selections):
        raise Unavailable
    validate_template(template)
    if sum(len(data) for _, data in selections) > ORIGINAL_BYTES - 8192:
        raise Unavailable
    output = io.BytesIO()
    names: dict[str, str] = {}
    rows = []
    with ZipFile(output, "w") as bundle:
        for number, picture in selections:
            if not 1 <= number <= 25 or not 0 < len(picture) <= (
                ORIGINAL_BYTES if originals else PREVIEW_BYTES
            ):
                raise Unavailable
            checksum = digest(picture)
            if checksum not in names:
                stem = template.replace("{number}", f"{number:02}").replace("{sha256}", checksum)
                extension = (
                    identify_original(picture).value if originals else "webp" if webp else "jpg"
                )
                names[checksum] = f"{stem}.{extension}"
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
                    "source": "originals including metadata"
                    if originals
                    else "synthetic previews"
                    if generated
                    else "authorized previews",
                    "items": rows,
                },
                sort_keys=True,
            ),
        )
    return output.getvalue()
