"""Finds SQLite connections that were opened and never closed."""

import contextlib
import sqlite3
from collections.abc import Iterator
from unittest import mock

import pytest


def _is_open(conn: sqlite3.Connection) -> bool:
    try:
        return conn.total_changes >= 0
    except sqlite3.ProgrammingError:     # "Cannot operate on a closed database."
        return False


@contextlib.contextmanager
def no_unclosed_databases() -> Iterator[None]:
    """
    Fails if a connection opened inside the block with sqlite3.connect() is still open at the end of it.

    Python's own warning about this can't be relied on: it only comes when the garbage collector gets to the
    connection, which is usually during a later test, or after the last one.
    """
    opened: list[tuple[str, sqlite3.Connection]] = []
    real_connect = sqlite3.connect

    def connect(database, *args, **kwargs):
        conn = real_connect(database, *args, **kwargs)
        opened.append((str(database), conn))
        return conn

    with mock.patch.object(sqlite3, "connect", connect):
        yield
    unclosed = [database for database, conn in opened if _is_open(conn)]
    if unclosed:
        pytest.fail(f"Left open: {', '.join(unclosed)}. `with sqlite3.connect(...)` only commits; use db_connection() "
                    "or contextlib.closing(...).")
