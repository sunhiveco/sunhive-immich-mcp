"""SQLite connections, principal links and configuration audit in one transaction boundary."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from sunhive_immich.adapters.database.sqlite._location import boundary, connect
from sunhive_immich.domain.accounts import (
    MAX_REMOTE_PRINCIPALS,
    AccountBinding,
    AccountLink,
    AccountSnapshot,
    AuditEntry,
    Connection,
    VerifiedAccount,
)
from sunhive_immich.domain.photos import Unavailable

_SCHEMA = (
    "CREATE TABLE account_issuer (id INTEGER PRIMARY KEY CHECK(id=1), issuer TEXT NOT NULL)",
    """CREATE TABLE connections (
        id TEXT PRIMARY KEY, label TEXT NOT NULL, host TEXT NOT NULL, owner TEXT NOT NULL,
        permissions TEXT NOT NULL, version TEXT NOT NULL, secret_id TEXT NOT NULL UNIQUE,
        enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)), revision INTEGER NOT NULL
    )""",
    """CREATE UNIQUE INDEX active_connection_owner ON connections(host, owner) WHERE enabled=1""",
    """CREATE TABLE links (
        id TEXT PRIMARY KEY, subject TEXT NOT NULL, client_id TEXT NOT NULL,
        connection_id TEXT NOT NULL REFERENCES connections(id), capabilities TEXT NOT NULL,
        enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)), revision INTEGER NOT NULL,
        UNIQUE(subject, client_id)
    )""",
    """CREATE INDEX active_connection_link ON links(connection_id) WHERE enabled=1""",
    """CREATE TABLE audit (
        id INTEGER PRIMARY KEY, action TEXT NOT NULL, target TEXT NOT NULL, at TEXT NOT NULL
    )""",
)


def _connection_record(row: sqlite3.Row) -> Connection:
    return Connection(
        UUID(row["id"]),
        row["label"],
        row["host"],
        UUID(row["owner"]),
        frozenset(json.loads(row["permissions"])),
        row["version"],
        bool(row["enabled"]),
        row["revision"],
        UUID(row["secret_id"]),
    )


def _link_record(row: sqlite3.Row) -> AccountLink:
    return AccountLink(
        UUID(row["id"]),
        row["subject"],
        row["client_id"],
        UUID(row["connection_id"]),
        frozenset(json.loads(row["capabilities"])),
        bool(row["enabled"]),
        row["revision"],
    )


def _audit(db: sqlite3.Connection, action: str, uid: UUID) -> None:
    db.execute(
        "INSERT INTO audit(action, target, at) VALUES (?, ?, ?)",
        (action, str(uid), datetime.now(UTC).isoformat()),
    )


def _get_connection(db: sqlite3.Connection, uid: UUID) -> Connection:
    row = db.execute("SELECT * FROM connections WHERE id=?", (str(uid),)).fetchone()
    if row is None:
        raise Unavailable
    return _connection_record(row)


class AccountRepository:
    def __init__(self, directory: Path, issuer: str | None = None) -> None:
        self._directory = directory
        with self._transaction(write=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in _SCHEMA:
                    db.execute(statement)
                db.execute("PRAGMA user_version=2")
            elif version == 1:
                db.execute("DROP INDEX active_connection_link")
                db.execute(
                    "CREATE INDEX active_connection_link ON links(connection_id) WHERE enabled=1"
                )
                db.execute("PRAGMA user_version=2")
            elif version != 2:
                raise Unavailable
            if issuer is not None:
                db.execute("INSERT OR IGNORE INTO account_issuer VALUES (1, ?)", (issuer,))
                if (
                    db.execute("SELECT issuer FROM account_issuer WHERE id=1").fetchone()[0]
                    != issuer
                ):
                    raise Unavailable

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with boundary(), closing(connect(self._directory, "sunhive-accounts.sqlite3")) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            with db:
                yield db

    def snapshot(self) -> AccountSnapshot:
        with self._transaction() as db:
            return AccountSnapshot(
                tuple(
                    _connection_record(r)
                    for r in db.execute("SELECT * FROM connections ORDER BY label, id")
                ),
                tuple(
                    _link_record(r)
                    for r in db.execute("SELECT * FROM links ORDER BY subject, client_id")
                ),
                tuple(
                    AuditEntry(r["action"], UUID(r["target"]), datetime.fromisoformat(r["at"]))
                    for r in db.execute(
                        "SELECT action, target, at FROM audit ORDER BY id DESC LIMIT 100"
                    )
                ),
            )

    def connection(self, uid: UUID) -> Connection:
        with self._transaction() as db:
            return _get_connection(db, uid)

    def references_secret(self, uid: UUID) -> bool:
        with self._transaction() as db:
            return (
                db.execute("SELECT id FROM connections WHERE secret_id=?", (str(uid),)).fetchone()
                is not None
            )

    def add_connection(self, connection: Connection) -> None:
        with self._transaction(write=True) as db:
            db.execute(
                """INSERT INTO connections(id,label,host,owner,permissions,version,secret_id,enabled,revision)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    str(connection.id),
                    connection.label,
                    connection.host,
                    str(connection.owner),
                    json.dumps(sorted(connection.permissions)),
                    connection.version,
                    str(connection.secret_id),
                    int(connection.enabled),
                    connection.revision,
                ),
            )
            _audit(db, "connection_added", connection.id)

    def rotate_key(self, prior: Connection, checked: VerifiedAccount, secret: UUID) -> Connection:
        if prior.owner != checked.owner or not prior.enabled:
            raise Unavailable
        with self._transaction(write=True) as db:
            change = db.execute(
                """UPDATE connections SET permissions=?, version=?, secret_id=?, revision=revision+1
                   WHERE id=? AND revision=? AND enabled=1""",
                (
                    json.dumps(sorted(checked.permissions)),
                    checked.version,
                    str(secret),
                    str(prior.id),
                    prior.revision,
                ),
            )
            if change.rowcount != 1:
                raise Unavailable
            _audit(db, "key_rotated", prior.id)
            return _get_connection(db, prior.id)

    def disable_connection(self, uid: UUID) -> None:
        with self._transaction(write=True) as db:
            changed = db.execute(
                "UPDATE connections SET enabled=0, revision=revision+1 WHERE enabled=1 AND id=?",
                (str(uid),),
            )
            if changed.rowcount != 1:
                raise Unavailable
            db.execute(
                "UPDATE links SET enabled=0, revision=revision+1 WHERE enabled=1 AND connection_id=?",
                (str(uid),),
            )
            _audit(db, "connection_disabled", uid)

    def add_link(
        self, subject: str, client_id: str, connection: UUID, capabilities: frozenset[str]
    ) -> AccountLink:
        with self._transaction(write=True) as db:
            if not _get_connection(db, connection).enabled:
                raise Unavailable
            if db.execute(
                "SELECT 1 FROM links WHERE connection_id=? AND enabled=1 AND subject<>?",
                (str(connection), subject),
            ).fetchone():
                raise Unavailable
            if (
                db.execute("SELECT count(*) FROM links WHERE enabled=1").fetchone()[0]
                >= MAX_REMOTE_PRINCIPALS
            ):
                raise Unavailable
            row = db.execute(
                """INSERT INTO links(id,subject,client_id,connection_id,capabilities,enabled,revision)
                   VALUES (?,?,?,?,?,1,1)
                   ON CONFLICT(subject,client_id) DO UPDATE SET connection_id=excluded.connection_id,
                       capabilities=excluded.capabilities, enabled=1, revision=links.revision+1
                   WHERE links.enabled=0
                   RETURNING *""",
                (
                    str(uuid4()),
                    subject,
                    client_id,
                    str(connection),
                    json.dumps(sorted(capabilities)),
                ),
            ).fetchone()
            if row is None:
                raise Unavailable
            linked = _link_record(row)
            _audit(db, "link_enabled", linked.id)
            return linked

    def disable_link(self, uid: UUID) -> None:
        with self._transaction(write=True) as db:
            changed = db.execute(
                "UPDATE links SET enabled=0, revision=revision+1 WHERE id=? AND enabled=1",
                (str(uid),),
            )
            if changed.rowcount != 1:
                raise Unavailable
            _audit(db, "link_disabled", uid)

    def binding(self, subject: str, client_id: str) -> AccountBinding | None:
        with self._transaction() as db:
            row = db.execute(
                """SELECT l.* FROM links l JOIN connections c ON c.id=l.connection_id
                   WHERE l.subject=? AND l.client_id=? AND l.enabled=1 AND c.enabled=1""",
                (subject, client_id),
            ).fetchone()
            if row is None:
                return None
            link = _link_record(row)
            return AccountBinding(_get_connection(db, link.connection_id), link)

    def require_binding(self, binding: AccountBinding) -> None:
        with self._transaction() as db:
            row = db.execute(
                """SELECT l.id FROM links AS l JOIN connections AS c ON c.id=l.connection_id
                   WHERE l.id=? AND l.revision=? AND c.id=? AND c.revision=?
                       AND l.enabled=1 AND c.enabled=1 AND l.subject=? AND l.client_id=?""",
                (
                    str(binding.link.id),
                    binding.link.revision,
                    str(binding.connection.id),
                    binding.connection.revision,
                    binding.link.subject,
                    binding.link.client_id,
                ),
            ).fetchone()
            if row is None:
                raise Unavailable
