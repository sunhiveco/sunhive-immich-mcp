"""Private SQLite admission and safe error translation for local repositories."""

import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sunhive_immich.domain.photos import Unavailable


@contextmanager
def boundary() -> Iterator[None]:
    try:
        yield
    except (
        sqlite3.Error,
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        raise Unavailable from None


def location(directory: Path | None, filename: str) -> str:
    if directory is None:
        return ":memory:"
    info = directory.stat()
    if (
        not directory.is_absolute()
        or directory.resolve(strict=True) != directory
        or not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != 0o700
        or Path(filename).name != filename
    ):
        raise Unavailable
    path = directory / filename
    # SQLite can open sidecars during recovery. Check them before touching the main file.
    for suffix in ("-journal", "-wal", "-shm", ""):
        candidate = path.with_name(path.name + suffix)
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            if not suffix:
                fd = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            continue
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600
        ):
            raise Unavailable
    return path.as_uri() + "?mode=rw"


def connect(directory: Path | None, filename: str) -> sqlite3.Connection:
    """Open admitted files in explicit transaction mode. The repository owns closure."""
    db = sqlite3.connect(location(directory, filename), uri=True, timeout=1, isolation_level=None)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        return db
    except BaseException:
        db.close()
        raise
