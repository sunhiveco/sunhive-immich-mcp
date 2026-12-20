"""Archive migrations run under the repository's immediate transaction."""

import sqlite3

from sunhive_immich.domain.photos import Unavailable

_V1 = (
    """CREATE TABLE roots(
        source TEXT PRIMARY KEY, selected TEXT NOT NULL, revision INTEGER NOT NULL)""",
    """CREATE TABLE versions(
        id TEXT PRIMARY KEY, source TEXT NOT NULL, parent TEXT NOT NULL, original TEXT NOT NULL,
        checksum TEXT NOT NULL, recipes TEXT NOT NULL, content BLOB NOT NULL,
        created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(source,original,recipes))""",
)


def _normalize(statement: str) -> str:
    return "".join(statement.split())


def migrate(connection: sqlite3.Connection) -> None:
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        if connection.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
            raise Unavailable
        for statement in _V1:
            connection.execute(statement)
        connection.execute("PRAGMA user_version=1")
    elif version != 1:
        raise Unavailable
    # Only accept the two known tables. In particular, reject triggers and views.
    rows = connection.execute("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY name")
    if tuple(_normalize(row[0]) for row in rows) != tuple(map(_normalize, _V1)):
        raise Unavailable
