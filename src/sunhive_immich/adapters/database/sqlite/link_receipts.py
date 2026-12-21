"""Durable, account-scoped evidence of links created by this application."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import UUID

from sunhive_immich.adapters.database.sqlite._location import boundary, connect


class LinkReceipts:
    def __init__(self, directory: Path, owner: UUID):
        self._directory = directory
        self._owner = str(owner)
        with self._connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS receipts(
                owner TEXT NOT NULL, link TEXT NOT NULL, signature TEXT NOT NULL,
                PRIMARY KEY(owner,link))""")

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        with boundary(), closing(connect(self._directory, "sunhive-links.sqlite3")) as db:
            yield db

    def remember(self, uid: UUID, signature: str) -> None:
        with self._connection() as db:
            db.execute(
                "INSERT INTO receipts(owner,link,signature) VALUES (?,?,?)",
                (self._owner, str(uid), signature),
            )

    def lookup(self, uid: UUID) -> str | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT signature FROM receipts WHERE owner=? AND link=?", (self._owner, str(uid))
            ).fetchone()
            return str(row[0]) if row else None

    def forget(self, uid: UUID) -> None:
        with self._connection() as db:
            db.execute("DELETE FROM receipts WHERE owner=? AND link=?", (self._owner, str(uid)))
