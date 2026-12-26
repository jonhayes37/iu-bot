"""Tests for testsupport/leaks.py, the check every test gets that no database connection is left open."""

import contextlib
import sqlite3

import pytest

from config import Database
from db.connection import db_connection
from testsupport.leaks import no_unclosed_databases


def test_a_connection_left_open_is_named(tmp_path):
    leaked = []

    with pytest.raises(pytest.fail.Exception, match="Left open: .*forgotten.db"):
        with no_unclosed_databases():
            leaked.append(sqlite3.connect(tmp_path / "forgotten.db"))

    leaked[0].close()


def test_with_connect_alone_does_not_close_it():
    with pytest.raises(pytest.fail.Exception, match="only commits"):
        with no_unclosed_databases():
            with sqlite3.connect(":memory:") as conn:
                conn.execute("SELECT 1")

    conn.close()


def test_closed_connections_are_fine(databases):
    databases(Database.MERCH)

    with no_unclosed_databases():
        with contextlib.closing(sqlite3.connect(":memory:")) as conn:
            conn.execute("SELECT 1")
        with db_connection(Database.MERCH) as conn:
            conn.execute("SELECT 1")
        with pytest.raises(sqlite3.OperationalError), db_connection(Database.MERCH) as conn:
            conn.execute("SELECT * FROM missing")
