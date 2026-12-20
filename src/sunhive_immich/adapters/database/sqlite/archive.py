"""Transactional archive repository. Use LocalArchive for directory admission."""

import json
import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from sunhive_immich.adapters.database.sqlite._schema import migrate
from sunhive_immich.domain.archive import MAX_VERSIONS, Entry, History, Rendition, digest
from sunhive_immich.domain.limits import PREVIEW_BYTES
from sunhive_immich.domain.photos import Unavailable


@contextmanager
def _boundary() -> Iterator[None]:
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


def _location(directory: Path | None) -> str:
    if directory is None:
        return ":memory:"
    path = directory / "sunhive-demo.sqlite3"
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


class SQLiteArchive:
    def __init__(self, directory: Path | None) -> None:
        with _boundary():
            self._connection = sqlite3.connect(
                _location(directory), uri=True, timeout=1, isolation_level=None
            )
            try:
                self._connection.execute("PRAGMA trusted_schema=OFF")
                self._connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, PREVIEW_BYTES + 512_000)
                with self._transaction(write=True):
                    migrate(self._connection)
            except BaseException:
                self._connection.close()
                raise

    def close(self) -> None:
        with _boundary():
            self._connection.close()

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[None]:
        # Begin reads explicitly so the root and entries come from the same snapshot.
        with _boundary(), self._connection:
            self._connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield

    def history(self, source: UUID) -> History:
        with self._transaction():
            return self._history(source)

    def _history(self, source: UUID) -> History:
        row = self._connection.execute(
            "SELECT selected,revision FROM roots WHERE source=?", (str(source),)
        ).fetchone()
        entries = []
        for key, parent, original, checksum, recipes, created in self._connection.execute(
            "SELECT id,parent,original,checksum,recipes,created FROM versions "
            "WHERE source=? ORDER BY rowid LIMIT ?",
            (str(source), MAX_VERSIONS + 1),
        ).fetchall():
            values = json.loads(recipes)
            if type(values) is not list:
                raise Unavailable
            entries.append(
                Entry(UUID(key), UUID(parent), original, checksum, tuple(values), created)
            )
        return History(
            source, UUID(row[0]) if row else source, row[1] if row else 0, tuple(entries)
        )

    def image(self, source: UUID, version: UUID) -> bytes:
        with _boundary():
            row = self._connection.execute(
                "SELECT content,checksum FROM versions WHERE source=? AND id=?",
                (str(source), str(version)),
            ).fetchone()
            if not row:
                raise Unavailable
            data = row[0]
            if (
                type(data) is not bytes
                or not 0 < len(data) <= PREVIEW_BYTES
                or digest(data) != row[1]
            ):
                raise Unavailable
            return data

    def apply(
        self, source: UUID, revision: int, primary: UUID | None, images: tuple[Rendition, ...]
    ) -> History:
        with self._transaction(write=True):
            before = self._history(source)
            used = self._connection.execute(
                "SELECT COALESCE(SUM(length(content)),0) FROM versions"
            ).fetchone()[0]
            for step in before.plan(revision, primary, images, used):
                image = step.image
                if not step.existing:
                    self._connection.execute(
                        "INSERT INTO versions(id,source,parent,original,checksum,recipes,content) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (
                            str(step.id),
                            str(source),
                            str(step.parent),
                            image.original,
                            image.checksum,
                            json.dumps(image.recipes),
                            image.content,
                        ),
                    )
                if self.image(source, step.id) != image.content:
                    raise Unavailable
            self._connection.execute(
                "INSERT OR REPLACE INTO roots(source,selected,revision) VALUES(?,?,?)",
                (str(source), str(primary or before.primary), revision + 1),
            )
            return self._history(source)
