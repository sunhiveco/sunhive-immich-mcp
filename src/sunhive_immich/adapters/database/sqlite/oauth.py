"""Private local users, single-use codes and rotating OAuth grants."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from sunhive_immich.adapters.database.sqlite._location import boundary, connect
from sunhive_immich.domain.oauth import Authorization, CodeProof, Grant, LocalUser, UserCredential
from sunhive_immich.domain.photos import Unavailable

ACCESS_SECONDS = 600
GRANT_SECONDS = 30 * 86400

_SCHEMA = (
    "CREATE TABLE issuer (id INTEGER PRIMARY KEY CHECK(id=1), url TEXT NOT NULL)",
    """CREATE TABLE users (
        subject TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
        enabled INTEGER NOT NULL CHECK(enabled IN (0, 1))
    )""",
    """CREATE TABLE codes (
        digest TEXT PRIMARY KEY, subject TEXT NOT NULL REFERENCES users(subject),
        client TEXT NOT NULL, redirect TEXT NOT NULL, challenge TEXT NOT NULL,
        binding TEXT NOT NULL, scopes TEXT NOT NULL, expires INTEGER NOT NULL, grant_id TEXT
    )""",
    """CREATE TABLE grants (
        id TEXT PRIMARY KEY, subject TEXT NOT NULL REFERENCES users(subject),
        client TEXT NOT NULL, binding TEXT NOT NULL, scopes TEXT NOT NULL,
        access TEXT UNIQUE NOT NULL, access_expires INTEGER NOT NULL,
        expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE refresh_secrets (
        digest TEXT PRIMARY KEY, grant_id TEXT NOT NULL REFERENCES grants(id) ON DELETE CASCADE,
        used INTEGER NOT NULL DEFAULT 0
    )""",
    "CREATE INDEX refresh_by_grant ON refresh_secrets(grant_id)",
)


def _grant(row: sqlite3.Row) -> Grant:
    return Grant(row["subject"], row["client"], row["binding"], frozenset(row["scopes"].split()))


class SQLiteOAuth:
    access_seconds = ACCESS_SECONDS

    def __init__(self, directory: Path, issuer: str) -> None:
        self._directory = directory
        with self._transaction(write=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in _SCHEMA:
                    db.execute(statement)
                db.execute("INSERT INTO issuer VALUES (1, ?)", (issuer,))
                db.execute("PRAGMA user_version=1")
            elif version != 1 or db.execute("SELECT url FROM issuer").fetchone()[0] != issuer:
                raise Unavailable

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with boundary(), closing(connect(self._directory, "sunhive-oauth.sqlite3")) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            with db:
                yield db

    def users(self) -> tuple[LocalUser, ...]:
        with self._transaction() as db:
            return tuple(
                LocalUser(row["subject"], row["username"], bool(row["enabled"]))
                for row in db.execute(
                    "SELECT subject, username, enabled FROM users ORDER BY username"
                )
            )

    def credential(self, username: str) -> UserCredential | None:
        with self._transaction() as db:
            row = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            return (
                UserCredential(
                    LocalUser(row["subject"], row["username"], bool(row["enabled"])),
                    row["password_hash"],
                )
                if row is not None
                else None
            )

    def add_user(self, credential: UserCredential) -> None:
        user = credential.user
        with self._transaction(write=True) as db:
            if db.execute("SELECT count(*) FROM users").fetchone()[0] >= 64:
                raise Unavailable
            db.execute(
                "INSERT INTO users VALUES (?, ?, ?, 1)",
                (user.subject, user.username, credential.password_hash),
            )

    def disable_user(self, subject: str) -> None:
        with self._transaction(write=True) as db:
            if (
                db.execute(
                    "UPDATE users SET enabled=0 WHERE subject=? AND enabled=1", (subject,)
                ).rowcount
                != 1
            ):
                raise Unavailable
            db.execute("DELETE FROM codes WHERE subject=?", (subject,))
            db.execute("UPDATE grants SET revoked=1 WHERE subject=?", (subject,))

    def save_code(
        self, code: str, request: Authorization, grant: Grant, now: int, expires: int
    ) -> None:
        with self._transaction(write=True) as db:
            db.execute("DELETE FROM codes WHERE expires<=?", (now,))
            db.execute("DELETE FROM grants WHERE expires<=? OR revoked=1", (now,))
            active = db.execute(
                "SELECT enabled FROM users WHERE subject=?", (grant.subject,)
            ).fetchone()
            if not active or not active[0]:
                raise Unavailable
            db.execute(
                "INSERT INTO codes VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                (
                    code,
                    grant.subject,
                    request.client_id,
                    request.redirect_uri,
                    request.challenge,
                    grant.binding,
                    " ".join(sorted(grant.scopes)),
                    expires,
                ),
            )

    def exchange(
        self, code: str, proof: CodeProof, access: str, refresh: str, now: int
    ) -> Grant | None:
        with self._transaction(write=True) as db:
            row = db.execute(
                """SELECT * FROM codes WHERE digest=? AND client=? AND redirect=? AND challenge=?
                   AND expires>? AND EXISTS (
                       SELECT 1 FROM users WHERE users.subject=codes.subject AND enabled=1
                   )""",
                (code, proof.client_id, proof.redirect_uri, proof.challenge, now),
            ).fetchone()
            if row is None:
                return None
            if row["grant_id"] is not None:
                db.execute("UPDATE grants SET revoked=1 WHERE id=?", (row["grant_id"],))
                return None
            db.execute(
                "UPDATE grants SET revoked=1 WHERE subject=? AND client=? AND revoked=0",
                (row["subject"], row["client"]),
            )
            uid = uuid4().hex
            db.execute(
                """INSERT INTO grants(id, subject, client, binding, scopes, access, access_expires,
                                      expires) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    uid,
                    row["subject"],
                    row["client"],
                    row["binding"],
                    row["scopes"],
                    access,
                    now + ACCESS_SECONDS,
                    now + GRANT_SECONDS,
                ),
            )
            db.execute("INSERT INTO refresh_secrets VALUES (?, ?, 0)", (refresh, uid))
            db.execute("UPDATE codes SET grant_id=? WHERE digest=?", (uid, code))
            return _grant(row)

    def refresh(
        self, client_id: str, prior: str, access: str, refresh: str, now: int
    ) -> Grant | None:
        with self._transaction(write=True) as db:
            row = db.execute(
                """SELECT g.*, r.used FROM refresh_secrets r JOIN grants g ON g.id=r.grant_id
                   JOIN users u ON u.subject=g.subject
                   WHERE r.digest=? AND g.client=? AND g.revoked=0 AND g.expires>? AND u.enabled=1""",
                (prior, client_id, now + ACCESS_SECONDS),
            ).fetchone()
            if row is None:
                return None
            if row["used"]:
                db.execute("UPDATE grants SET revoked=1 WHERE id=?", (row["id"],))
                return None
            # Keep old digests to detect reuse, with an absolute bound per grant family.
            if (
                db.execute(
                    "SELECT count(*) FROM refresh_secrets WHERE grant_id=?", (row["id"],)
                ).fetchone()[0]
                >= 8640
            ):
                db.execute("UPDATE grants SET revoked=1 WHERE id=?", (row["id"],))
                return None
            db.execute("UPDATE refresh_secrets SET used=1 WHERE digest=?", (prior,))
            db.execute("INSERT INTO refresh_secrets VALUES (?, ?, 0)", (refresh, row["id"]))
            db.execute(
                "UPDATE grants SET access=?, access_expires=? WHERE id=?",
                (access, now + ACCESS_SECONDS, row["id"]),
            )
            return _grant(row)

    def verify(self, access: str, now: int) -> Grant | None:
        with self._transaction() as db:
            row = db.execute(
                """SELECT g.* FROM grants g JOIN users u ON u.subject=g.subject
                   WHERE g.access=? AND g.access_expires>? AND g.expires>? AND g.revoked=0
                         AND u.enabled=1""",
                (access, now, now),
            ).fetchone()
            return _grant(row) if row is not None else None

    def revoke(self, client_id: str, secret: str) -> None:
        with self._transaction(write=True) as db:
            db.execute(
                """UPDATE grants SET revoked=1 WHERE client=? AND (access=? OR id IN (
                       SELECT grant_id FROM refresh_secrets WHERE digest=?
                   ))""",
                (client_id, secret, secret),
            )
