"""Private local demo archive. No Immich database or server filesystem access."""

import json
import os
import sqlite3
from pathlib import Path
from uuid import UUID, uuid4

from sunhive_immich.domain.archive import Entry, History, Rendition, digest
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Unavailable


class LocalArchive:
    def __init__(self, directory: Path | None = None):
        name = ":memory:"
        if directory is not None:
            if (
                not directory.is_absolute()
                or directory.resolve() != directory
                or not directory.is_dir()
            ):
                raise Unavailable
            info = directory.stat()
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise Unavailable
            path = directory / "sunhive-demo.sqlite3"
            if path.is_symlink() or (
                path.exists()
                and (
                    not path.is_file()
                    or path.stat().st_nlink != 1
                    or path.stat().st_uid != os.geteuid()
                )
            ):
                raise Unavailable
            name = str(path)
        self.db = sqlite3.connect(name, timeout=1)
        try:
            if self.db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
                raise Unavailable
            self.db.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS roots(source TEXT PRIMARY KEY,selected TEXT NOT NULL,revision INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS versions(
             id TEXT PRIMARY KEY,source TEXT NOT NULL,parent TEXT NOT NULL,original TEXT NOT NULL,
             checksum TEXT NOT NULL,recipes TEXT NOT NULL,content BLOB NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP,
             UNIQUE(source,original,recipes));
            PRAGMA user_version=1;
            COMMIT;
            """)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        self.db.close()

    def history(self, source: UUID) -> History:
        row = self.db.execute(
            "SELECT selected,revision FROM roots WHERE source=?", (str(source),)
        ).fetchone()
        entries = tuple(
            Entry(UUID(i), UUID(p), o, h, tuple(json.loads(r)), t)
            for i, p, o, h, r, t in self.db.execute(
                "SELECT id,parent,original,checksum,recipes,created FROM versions WHERE source=? ORDER BY rowid",
                (str(source),),
            )
        )
        return History(source, UUID(row[0]) if row else source, row[1] if row else 0, entries)

    def image(self, source: UUID, version: UUID) -> bytes:
        row = self.db.execute(
            "SELECT content,checksum FROM versions WHERE source=? AND id=?",
            (str(source), str(version)),
        ).fetchone()
        if not row or digest(row[0]) != row[1]:
            raise Unavailable
        return bytes(row[0])

    def apply(
        self, source: UUID, revision: int, primary: UUID | None, images: tuple[Rendition, ...]
    ) -> History:
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            before = self.history(source)
            if revision != before.revision or (primary is None) == (not images):
                raise Refused
            if primary is not None and primary not in {source, *(e.id for e in before.entries)}:
                raise Refused
            parent = source
            for index, item in enumerate(images):
                if (
                    item.source != source
                    or item.recipes != images[-1].recipes[: index + 1]
                    or item.original != images[-1].original
                ):
                    raise Refused
                prior = next(
                    (
                        e
                        for e in before.entries
                        if e.recipes == item.recipes and e.original == item.original
                    ),
                    None,
                )
                if prior:
                    if (
                        prior.checksum != item.checksum
                        or prior.parent != parent
                        or self.image(source, prior.id) != item.content
                    ):
                        raise Refused
                    parent = prior.id
                    continue
                child = uuid4()
                self.db.execute(
                    "INSERT INTO versions(id,source,parent,original,checksum,recipes,content) VALUES(?,?,?,?,?,?,?)",
                    (
                        str(child),
                        str(source),
                        str(parent),
                        item.original,
                        item.checksum,
                        json.dumps(item.recipes),
                        item.content,
                    ),
                )
                if self.image(source, child) != item.content:
                    raise Refused
                parent = child
            if (
                self.db.execute(
                    "SELECT COUNT(*),COALESCE(SUM(length(content)),0) FROM versions"
                ).fetchone()[1]
                > 64 * 1024 * 1024
                or len(self.history(source).entries) > 32
            ):
                raise Refused
            self.db.execute(
                "INSERT OR REPLACE INTO roots VALUES(?,?,?)",
                (str(source), str(primary or before.primary), revision + 1),
            )
            return self.history(source)
