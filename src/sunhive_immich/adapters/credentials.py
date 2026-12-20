"""Explicit file reader for adapter harnesses. No implicit home path or live CLI mode."""

import os
import stat
from pathlib import Path

from sunhive_immich.domain.photos import Unavailable


def read_secret(path: Path) -> str:
    try:
        if not path.is_absolute() or path.resolve(strict=True) != path:
            raise Unavailable
        parent = path.parent.stat()
        if parent.st_uid != os.getuid() or parent.st_mode & 0o077:
            raise Unavailable
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            s = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(s.st_mode)
                or s.st_nlink != 1
                or s.st_uid != os.getuid()
                or s.st_mode & 0o077
            ):
                raise Unavailable
            raw = stream.read(4097)
            if len(raw) > 4096:
                raise Unavailable
            token = raw.decode("ascii").removesuffix("\n")
            if not token or not all(33 <= ord(c) <= 126 for c in token):
                raise Unavailable
            return token
    except (OSError, ValueError, RuntimeError, AttributeError):
        raise Unavailable from None
