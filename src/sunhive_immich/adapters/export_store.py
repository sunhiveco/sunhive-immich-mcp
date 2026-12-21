"""Session-owned exports under one trusted private directory. Never accept a path."""

import os
import re
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from secrets import token_hex

from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import ORIGINAL_BYTES, Export, ImportFile, identify_original


class PrivateExports:
    def __init__(self, directory: Path) -> None:
        self._path = directory
        self._owned: dict[str, tuple[Export, int, int]] = {}
        with self._root() as root:
            self._identity = os.fstat(root)

    @contextmanager
    def _root(self) -> Iterator[int]:
        try:
            if not self._path.is_absolute() or self._path.resolve(strict=True) != self._path:
                raise Unavailable
            fd = os.open(self._path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
            try:
                info = os.fstat(fd)
                if (
                    info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o700
                    or not os.path.samestat(info, getattr(self, "_identity", info))
                ):
                    raise Unavailable
                yield fd
            finally:
                os.close(fd)
        except (OSError, RuntimeError, ValueError):
            raise Unavailable from None

    def save(self, data: bytes, *, gallery: bool) -> Export:
        if not 0 < len(data) <= ORIGINAL_BYTES or len(self._owned) >= 32:
            raise Unavailable
        name = "sunhive-" + token_hex(16) + (".zip" if gallery else ".original")
        record = Export(name, len(data), digest(data))
        with self._root() as root:
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
            fd = os.open(name, flags, 0o600, dir_fd=root)
            try:
                with os.fdopen(fd, "wb") as stream:
                    if stream.write(data) != len(data):
                        raise Unavailable
                    stream.flush()
                    os.fsync(fd)
                    info = os.fstat(fd)
                self._owned[name] = (record, info.st_dev, info.st_ino)
                return self._verify(root, name)
            except BaseException:
                self._owned.pop(name, None)
                os.unlink(name, dir_fd=root)
                raise

    @staticmethod
    def _read(root: int, name: str, limit: int) -> ImportFile:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) != 0o600
                or not 0 < info.st_size <= limit
            ):
                raise Unavailable
            data = stream.read(info.st_size + 1)
            after = os.fstat(fd)
            if (
                len(data) != info.st_size
                or info.st_ctime_ns != after.st_ctime_ns
                or not os.path.samestat(info, os.stat(name, dir_fd=root, follow_symlinks=False))
            ):
                raise Unavailable
            return ImportFile(name, data, (info.st_dev, info.st_ino, info.st_ctime_ns))

    def _exported(self, root: int, name: str, limit: int) -> ImportFile:
        if name not in self._owned:
            raise Unavailable
        record, dev, inode = self._owned[name]
        image = self._read(root, name, limit)
        if (
            image.identity[:2] != (dev, inode)
            or len(image.data) != record.size
            or digest(image.data) != record.sha256
        ):
            raise Unavailable
        return image

    def _verify(self, root: int, name: str) -> Export:
        self._exported(root, name, ORIGINAL_BYTES)
        return self._owned[name][0]

    def load(self, name: str, *, exported: bool, original: bool = False) -> ImportFile:
        limit = ORIGINAL_BYTES if original else PREVIEW_BYTES
        with self._root() as root:
            if exported:
                if not name.endswith(".original"):
                    raise Unavailable
                image = self._exported(root, name, limit)
            else:
                if not re.fullmatch(
                    r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}\.[a-z0-9]{3,4}", name, re.I | re.ASCII
                ):
                    raise Unavailable
                folder = os.open("inbox", os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=root)
                try:
                    info = os.fstat(folder)
                    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                        raise Unavailable
                    item = self._read(folder, name, limit)
                    image = ImportFile(name, item.data, (info.st_dev, info.st_ino, *item.identity))
                finally:
                    os.close(folder)
            suffix = name.rsplit(".", 1)[-1].lower()
            if original:
                media = identify_original(image.data)
                if not exported and ("jpg" if suffix == "jpeg" else suffix) != media.value:
                    raise Unavailable
            elif (not exported and suffix not in ("jpg", "jpeg")) or not image.data.startswith(
                b"\xff\xd8"
            ):
                raise Unavailable
            return image

    def inspect(self, name: str) -> Export:
        with self._root() as root:
            return self._verify(root, name)

    def remove(self, expected: Export) -> None:
        with self._root() as root:
            if self._verify(root, expected.file) != expected:
                raise Unavailable
            os.unlink(expected.file, dir_fd=root)
            del self._owned[expected.file]
