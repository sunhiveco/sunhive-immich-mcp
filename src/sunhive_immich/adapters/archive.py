"""Select a private local workbench directory or an ephemeral in-memory archive."""

import os
import stat
from pathlib import Path

from sunhive_immich.adapters.database.sqlite.archive import SQLiteArchive
from sunhive_immich.domain.photos import Unavailable


class LocalArchive(SQLiteArchive):
    def __init__(self, directory: Path | None = None) -> None:
        if directory is not None:
            try:
                if not directory.is_absolute() or directory.resolve(strict=True) != directory:
                    raise Unavailable
                info = directory.stat()
                if (
                    not stat.S_ISDIR(info.st_mode)
                    or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o700
                ):
                    raise Unavailable
            except (OSError, ValueError, RuntimeError):
                raise Unavailable from None
        super().__init__(directory)
