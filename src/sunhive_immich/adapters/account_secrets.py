"""Owner-only key files addressed by generated account secret IDs."""

import os
import stat
from pathlib import Path
from uuid import UUID

from sunhive_immich.adapters.credentials import read_secret
from sunhive_immich.domain.photos import Unavailable


class AccountSecrets:
    def __init__(self, directory: Path) -> None:
        self._directory = directory
        try:
            self._check_directory()
        except OSError:
            raise Unavailable from None

    def _check_directory(self) -> None:
        root = self._directory
        info = root.stat()
        if (
            not root.is_absolute()
            or root.resolve(strict=True) != root
            or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700
        ):
            raise Unavailable

    def path_for(self, uid: UUID) -> Path:
        self._check_directory()
        if not isinstance(uid, UUID) or not uid.int:
            raise Unavailable
        return self._directory / f"immich-{uid.hex}.key"

    def create(self, uid: UUID, key: str) -> None:
        try:
            path = self.path_for(uid)
            if not 1 <= len(key) <= 4096 or any(not 33 <= ord(char) <= 126 for char in key):
                raise Unavailable
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(key.encode("ascii"))
                    stream.flush()
                    os.fsync(stream.fileno())
                root = os.open(self._directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    os.fsync(root)
                finally:
                    os.close(root)
            except OSError:
                path.unlink(missing_ok=True)
                raise
        except OSError:
            raise Unavailable from None

    def read(self, uid: UUID) -> str:
        try:
            return read_secret(self.path_for(uid))
        except OSError:
            raise Unavailable from None

    def discard(self, uid: UUID) -> None:
        try:
            self.path_for(uid).unlink()
        except OSError:
            raise Unavailable from None
