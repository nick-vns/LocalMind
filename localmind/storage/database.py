import sqlite3
from pathlib import Path

from .migrations import migrate


def open_database(path: Path) -> sqlite3.Connection:
    """Open an ordinary SQLite database for legacy tooling and tests."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        migrate(connection)
        return connection
    except BaseException:
        connection.close()
        raise
