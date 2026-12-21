"""Bounded private spool. Only acknowledged bytes survive an interrupted append."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import UUID

from sunhive_immich.adapters.database.sqlite._location import boundary, connect
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import ORIGINAL_BYTES, Stage, TransferStatus


class UploadJournal:
    def __init__(self, directory: Path, owner: UUID):
        self._directory = directory
        self._name = f"sunhive-uploads-{owner.hex}.sqlite3"
        with self._open() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                if db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                    raise Unavailable
                db.execute("""CREATE TABLE stages(
                    handle TEXT PRIMARY KEY, size INTEGER NOT NULL, checksum TEXT NOT NULL,
                    deadline REAL NOT NULL, received INTEGER NOT NULL, state TEXT NOT NULL,
                    payload BLOB NOT NULL)""")
                db.execute("PRAGMA user_version=1")
            elif version != 1:
                raise Unavailable

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        with boundary(), closing(connect(self._directory, self._name)) as db:
            db.execute("PRAGMA secure_delete=ON")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, ORIGINAL_BYTES + 8192)
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db

    def pending(self, now: float) -> list[Stage]:
        with self._open() as db:
            db.execute("DELETE FROM stages WHERE deadline<=?", (now,))
            records: list[Stage] = []
            for key, size, checksum, deadline, received, data in db.execute(
                "SELECT handle,size,checksum,deadline,received,substr(payload,1,received) "
                "FROM stages WHERE state='staging' LIMIT 5"
            ):
                if (
                    len(records) >= 4
                    or not 0 <= received <= size <= ORIGINAL_BYTES
                    or len(data) != received
                ):
                    raise Unavailable
                records.append(Stage(key, size, checksum, deadline, data))
            return records

    def reserve(self, stage: Stage, now: float) -> None:
        with self._open() as db:
            db.execute("DELETE FROM stages WHERE deadline<=?", (now,))
            if db.execute("SELECT COUNT(*) FROM stages WHERE state='staging'").fetchone()[0] >= 4:
                raise Unavailable
            db.execute(
                "INSERT INTO stages VALUES (?,?,?,?,0,'staging',zeroblob(?))",
                (stage.handle, stage.size, stage.checksum, stage.deadline, stage.size),
            )

    def append(self, key: str, offset: int, data: bytes) -> None:
        with self._open() as db:
            row = db.execute(
                "SELECT rowid FROM stages WHERE handle=? AND received=? AND state='staging'",
                (key, offset),
            ).fetchone()
            if not row:
                raise Unavailable
            with db.blobopen("stages", "payload", row[0]) as blob:
                blob.seek(offset)
                blob.write(data)
            db.execute("UPDATE stages SET received=? WHERE handle=?", (offset + len(data), key))

    def mark(self, key: str, state: str) -> None:
        with self._open() as db:
            prior = (
                "uncertain" if state in {"created", "duplicate", "denied", "invalid"} else "staging"
            )
            changed = db.execute(
                "UPDATE stages SET state=?,payload=X'' WHERE handle=? AND state=?",
                (state, key, prior),
            )
            if changed.rowcount != 1:
                raise Unavailable
            db.execute(
                "DELETE FROM stages WHERE rowid IN (SELECT rowid FROM stages WHERE state!='staging' ORDER BY rowid DESC LIMIT -1 OFFSET 128)"
            )

    def status(self, key: str, now: float) -> TransferStatus:
        with self._open() as db:
            row = db.execute(
                "SELECT received,size,checksum,state FROM stages WHERE handle=? AND deadline>?",
                (key, now),
            ).fetchone()
            if not row:
                raise Unavailable
            return TransferStatus(*row)
