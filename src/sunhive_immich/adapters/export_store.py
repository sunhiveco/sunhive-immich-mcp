"""Session-owned exports under one trusted private directory. Never accept a path."""

import os
import re
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from secrets import token_hex
from time import time

from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import (
    MAX_FOLDER_BYTES,
    MAX_FOLDER_ITEMS,
    ORIGINAL_BYTES,
    Export,
    FolderFile,
    ImportFile,
    identify_original,
)


class PrivateExports:
    def __init__(self, directory: Path) -> None:
        self._path = directory
        self._children: dict[str, dict[str, tuple[Export, int, int]]] = {}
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
        return self._save(data, ".zip" if gallery else ".original")

    def save_preview(self, data: bytes) -> Export:
        if not data.startswith(b"\xff\xd8") or len(data) > PREVIEW_BYTES:
            raise Unavailable
        return self._save(data, ".jpg")

    def _save(self, data: bytes, suffix: str) -> Export:
        if not 0 < len(data) <= ORIGINAL_BYTES or len(self._owned) >= 32:
            raise Unavailable
        name = "sunhive-" + token_hex(16) + suffix
        with self._root() as root:
            self._owned[name] = self._write(root, name, data)
            return self._owned[name][0]

    @classmethod
    def _write(cls, root: int, name: str, data: bytes) -> tuple[Export, int, int]:
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
        fd = os.open(name, flags, 0o600, dir_fd=root)
        try:
            with os.fdopen(fd, "wb") as stream:
                if stream.write(data) != len(data):
                    raise Unavailable
                stream.flush()
                os.fsync(fd)
                info = os.fstat(fd)
            if cls._read(root, name, len(data)).data != data:
                raise Unavailable
            return Export(name, len(data), digest(data)), info.st_dev, info.st_ino
        except BaseException:
            os.unlink(name, dir_fd=root)
            raise

    def save_folder(self, files: tuple[FolderFile, ...]) -> Export:
        total = sum(len(item.data) for item in files)
        if (
            len(self._owned) >= 32
            or not 2 <= len(files) <= MAX_FOLDER_ITEMS + 1
            or total > MAX_FOLDER_BYTES
            or files[-1].name != "manifest.json"
            or len({item.name for item in files}) != len(files)
            or any(not 0 < len(item.data) <= PREVIEW_BYTES for item in files)
            or any(
                not re.fullmatch(r"preview-[0-9]{3}\.(jpg|webp)", item.name) for item in files[:-1]
            )
        ):
            raise Unavailable
        name = "sunhive-" + token_hex(16)
        children = {}
        with self._root() as root:
            os.mkdir(name, 0o700, dir_fd=root)
            folder = os.open(name, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW, dir_fd=root)
            try:
                info = os.fstat(folder)
                for item in files:
                    children[item.name] = self._write(folder, item.name, item.data)
                os.fsync(folder)
            except BaseException:
                for child in children:
                    os.unlink(child, dir_fd=folder)
                os.rmdir(name, dir_fd=root)
                raise
            finally:
                os.close(folder)
        receipt = Export(name, total, digest(files[-1].data))
        self._owned[name] = (receipt, info.st_dev, info.st_ino)
        self._children[name] = children
        return receipt

    def _folder(self, root: int, name: str, *, remove: bool = False) -> Export:
        record, dev, inode = self._owned[name]
        children = self._children[name]
        folder = os.open(name, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW, dir_fd=root)
        try:
            info = os.fstat(folder)
            if (
                (info.st_dev, info.st_ino) != (dev, inode)
                or stat.S_IMODE(info.st_mode) != 0o700
                or info.st_uid != os.geteuid()
                or set(os.listdir(folder)) != set(children)
            ):
                raise Unavailable
            for child, (entry, device, number) in children.items():
                image = self._read(folder, child, entry.size)
                if image.identity[:2] != (device, number) or digest(image.data) != entry.sha256:
                    raise Unavailable
            if remove:
                for child in children:
                    os.unlink(child, dir_fd=folder)
                os.rmdir(name, dir_fd=root)
                del self._children[name]
            return record
        finally:
            os.close(folder)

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
        if name in self._children:
            return self._folder(root, name)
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

    def aged(self, hours: int) -> list[Export]:
        if not 0 <= hours <= 8760:
            raise Unavailable
        cutoff = time() - 3600 * hours
        candidates = []
        with self._root() as root:
            for name in self._owned:
                info = os.stat(name, dir_fd=root, follow_symlinks=False)
                if hours == 0 or info.st_mtime <= cutoff:
                    candidates.append(self._verify(root, name))
        return candidates

    def inspect(self, name: str) -> Export:
        with self._root() as root:
            return self._verify(root, name)

    def remove(self, expected: Export) -> None:
        with self._root() as root:
            if self._verify(root, expected.file) != expected:
                raise Unavailable
            if expected.file in self._children:
                self._folder(root, expected.file, remove=True)
            else:
                os.unlink(expected.file, dir_fd=root)
            del self._owned[expected.file]
