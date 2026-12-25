"""Durable, instance- and owner-scoped publication receipts."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from uuid import UUID

from sunhive_immich.adapters.database.sqlite._location import boundary, connect
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import Copy, VersionPublication, VersionReceipt


class VersionLineage:
    def __init__(self, directory: Path, owner: UUID, instance: str):
        if not owner.int or not 0 < len(instance) <= 512:
            raise Unavailable
        self._directory = directory
        self._owner = str(owner)
        self._instance = instance
        with self._connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS publications(
                instance TEXT NOT NULL, owner TEXT NOT NULL, request TEXT NOT NULL,
                source TEXT NOT NULL, captured_at TEXT NOT NULL, preview_sha256 TEXT NOT NULL,
                output_sha256 TEXT NOT NULL, album TEXT, derived TEXT,
                status TEXT NOT NULL CHECK(status IN ('pending','created','duplicate')),
                PRIMARY KEY(instance,owner,request), UNIQUE(instance,owner,derived))""")

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        with boundary(), closing(connect(self._directory, "sunhive-version-lineage.sqlite3")) as db:
            yield db

    def reserve(self, publication: VersionPublication) -> None:
        with self._connection() as db:
            db.execute(
                """INSERT INTO publications(instance,owner,request,source,captured_at,
                preview_sha256,output_sha256,album,status) VALUES(?,?,?,?,?,?,?,?,'pending')""",
                (
                    self._instance,
                    self._owner,
                    publication.request,
                    str(publication.source),
                    publication.captured_at.isoformat(),
                    publication.source_preview_sha256,
                    publication.output_sha256,
                    str(publication.album) if publication.album else None,
                ),
            )

    def finish(self, publication: VersionPublication, copy: Copy) -> None:
        if (
            copy.source != publication.source
            or copy.sha256 != publication.output_sha256
            or (not copy.duplicate and copy.asset == publication.source)
            or copy.album != (None if copy.duplicate else publication.album)
        ):
            raise Unavailable
        status = "duplicate" if copy.duplicate else "created"
        with self._connection() as db:
            written = db.execute(
                """UPDATE publications SET status=?,derived=? WHERE instance=? AND owner=?
                AND request=? AND status='pending' AND source=? AND captured_at=?
                AND preview_sha256=? AND output_sha256=? AND album IS ?""",
                (
                    status,
                    None if copy.duplicate else str(copy.asset),
                    self._instance,
                    self._owner,
                    publication.request,
                    str(publication.source),
                    publication.captured_at.isoformat(),
                    publication.source_preview_sha256,
                    publication.output_sha256,
                    str(publication.album) if publication.album else None,
                ),
            )
            if written.rowcount != 1:
                raise Unavailable

    def lookup(self, derived: UUID) -> VersionReceipt | None:
        with self._connection() as db:
            row = db.execute(
                """SELECT request,source,captured_at,preview_sha256,output_sha256,album
                FROM publications WHERE instance=? AND owner=? AND derived=? AND status='created'""",
                (self._instance, self._owner, str(derived)),
            ).fetchone()
            if row is None:
                return None
            request, source, capture_time, preview, output, album = row
            return VersionReceipt(
                VersionPublication(
                    request,
                    UUID(source),
                    datetime.fromisoformat(capture_time),
                    preview,
                    output,
                    UUID(album) if album else None,
                ),
                derived,
            )
