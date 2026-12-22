"""Tests for db/initialize.py"""

import logging
import sqlite3

from config import Database
from db.initialize import COLUMN_MIGRATIONS, initialize_databases


def _tables(path) -> set[str]:
    conn = sqlite3.connect(path)
    try:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()


def _columns(path, table) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    finally:
        conn.close()


class TestInitializeDatabases:
    """initialize_databases builds every configured database from its schema at startup."""

    def test_creates_each_configured_database(self, all_databases):
        for db, path in all_databases.items():
            assert path.exists(), db
            assert _tables(path), db

    def test_every_database_has_a_schema_file(self):
        for db in Database:
            assert db.schema_path.is_file(), db

    def test_success_is_logged_when_every_database_worked(self, databases, caplog):
        with caplog.at_level(logging.INFO, logger="iu-bot"):
            databases(Database.MERCH)

        assert caplog.messages[-1] == "All databases initialized successfully."

    def test_skips_databases_that_are_not_configured(self, databases, caplog):
        with caplog.at_level(logging.INFO, logger="iu-bot"):
            databases(Database.MERCH)

        assert Database.LISTS.path is None
        assert "skipping the lists database: DB_PATH_LISTS is not set" in caplog.text

    def test_creates_missing_parent_folders(self, tmp_path, monkeypatch):
        nested = tmp_path / "a" / "b" / "merch.db"
        monkeypatch.setenv("DB_PATH_MERCH", str(nested))

        initialize_databases()

        assert nested.exists()

    def test_running_twice_keeps_the_data(self, databases, execute, query):
        databases(Database.MERCH)
        execute(Database.MERCH, "INSERT INTO users (user_id, balance) VALUES (1, 99)")

        initialize_databases()

        assert query(Database.MERCH, "SELECT balance FROM users")[0]["balance"] == 99

    def test_one_bad_database_does_not_stop_the_others(self, tmp_path, monkeypatch, caplog):
        broken = tmp_path / "broken.db"
        broken.write_text("this is not a sqlite file, and it is long enough to be checked" * 5)
        monkeypatch.setenv("DB_PATH_BOT", str(broken))
        good = tmp_path / "merch.db"
        monkeypatch.setenv("DB_PATH_MERCH", str(good))

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            initialize_databases()

        assert "Failed to initialize DB" in caplog.text
        assert caplog.messages[-1] == \
            "Not every database was initialized. Failed (see the errors above): bot"
        assert "All databases initialized successfully." not in caplog.text
        assert "users" in _tables(good)

    def test_a_missing_schema_file_is_reported_and_does_not_crash(self, tmp_path, monkeypatch, caplog):
        monkeypatch.setattr("config.SCHEMA_DIR", tmp_path / "no_schemas_here")
        monkeypatch.setenv("DB_PATH_MERCH", str(tmp_path / "merch.db"))

        with caplog.at_level(logging.CRITICAL, logger="iu-bot"):
            initialize_databases()

        assert "Could not find schema file" in caplog.text
        assert "All databases initialized successfully." not in caplog.text

    def test_reports_rows_that_break_a_foreign_key(self, tmp_path, monkeypatch, caplog):
        path = tmp_path / "lists.db"
        monkeypatch.setenv("DB_PATH_LISTS", str(path))
        initialize_databases()
        conn = sqlite3.connect(path)  # foreign keys are off on a plain connection, so this is allowed
        conn.execute("INSERT INTO list_submissions (event_id, user_id, username, raw_text, cleaned_text) "
                     "VALUES ('ghost', 1, 'a', 'x', 'x')")
        conn.commit()
        conn.close()

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            initialize_databases()

        assert "reference rows that don't exist" in caplog.text


class TestColumnMigrations:
    """COLUMN_MIGRATIONS brings databases created before a column existed up to date."""

    MIGRATION = (Database.TOURNAMENTS, "tournaments", "note", "TEXT")

    def test_an_old_database_gains_the_column_and_keeps_its_rows(self, databases, execute, query, monkeypatch):
        databases(Database.TOURNAMENTS)
        execute(Database.TOURNAMENTS, "INSERT INTO tournaments (tournament_id, name) VALUES ('t1', 'Best Song')")
        monkeypatch.setattr("db.initialize.COLUMN_MIGRATIONS", [self.MIGRATION])

        initialize_databases()
        initialize_databases()      # already there: nothing to do

        assert [tuple(row) for row in query(Database.TOURNAMENTS, "SELECT name, note FROM tournaments")] == [
            ("Best Song", None)]

    def test_a_database_that_is_not_configured_is_skipped(self, monkeypatch, caplog):
        monkeypatch.setattr("db.initialize.COLUMN_MIGRATIONS", [self.MIGRATION])

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            initialize_databases()

        assert not caplog.text

    def test_a_failure_is_reported_and_startup_carries_on(self, databases, monkeypatch, caplog):
        def broken(*_):
            raise sqlite3.OperationalError("disk I/O error")

        monkeypatch.setattr("db.initialize.COLUMN_MIGRATIONS", [self.MIGRATION])
        monkeypatch.setattr("db.initialize.ensure_column", broken)

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            databases(Database.TOURNAMENTS)

        assert "Failed to add tournaments.note" in caplog.text
        assert caplog.messages[-1].endswith("Failed (see the errors above): tournaments")


def test_every_migrated_column_is_in_the_schema_too(databases, monkeypatch):
    """New databases are made from the schemas alone, so a column can't be only in COLUMN_MIGRATIONS."""
    monkeypatch.setattr("db.initialize.COLUMN_MIGRATIONS", [])
    paths = databases(*Database)

    for db, table, column, _ in COLUMN_MIGRATIONS:
        assert column in _columns(paths[db], table)
