"""Tests for db/initialize.py: rebuilding the ballot tables so a 2nd or 3rd choice can be left out."""

import contextlib
import logging
import sqlite3

import pytest

from config import Database
from db.initialize import BALLOT_TABLES, _allow_partial_ballots, initialize_databases

HMA_BALLOTS = [(1, 2026, "soty", "A", "B", "C", "2026-12-05 10:00:00"),
               (2, 2026, "soty", "B", "C", "A", "2026-12-06 11:00:00"),
               (1, 2026, "aoty", "D", "E", "F", "2026-12-07 12:00:00")]
HOF_BALLOTS = [(1, 2026, "IU", "BTS", "EXO", "2026-12-05 10:00:00")]


@pytest.fixture(name="old_databases")
def _old_databases(tmp_path, monkeypatch):
    """hmas.db and hall_of_fame.db as created when every choice was required, with ballots in them."""
    paths = {}
    for (db, table, table_sql), ballots in zip(BALLOT_TABLES, (HMA_BALLOTS, HOF_BALLOTS)):
        paths[table] = tmp_path / f"{db.value}.db"
        monkeypatch.setenv(db.env_var, str(paths[table]))
        with contextlib.closing(sqlite3.connect(paths[table])) as conn:
            conn.execute(table_sql.replace("_choice TEXT,", "_choice TEXT NOT NULL,"))
            conn.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * len(ballots[0]))})", ballots)
            conn.commit()
    return paths


def _rows(path, table):
    with contextlib.closing(sqlite3.connect(path)) as conn:
        return conn.execute(f"SELECT * FROM {table} ORDER BY submitted_at").fetchall()


def test_every_ballot_is_kept(old_databases):
    initialize_databases()

    assert _rows(old_databases["hma_votes"], "hma_votes") == HMA_BALLOTS
    assert _rows(old_databases["hall_of_fame_votes"], "hall_of_fame_votes") == HOF_BALLOTS


@pytest.mark.parametrize("table, partial, empty", [
    ("hma_votes", (9, 2021, "soty", "A", None, None, None), (10, 2021, "soty", None, None, None, None)),
    ("hall_of_fame_votes", (9, 2022, "IU", "BTS", None, None), (10, 2022, None, None, None, None)),
])
def test_a_ballot_can_then_leave_choices_out_but_not_the_first(old_databases, table, partial, empty):
    initialize_databases()

    insert = f"INSERT INTO {table} VALUES ({', '.join('?' * len(partial))})"
    with contextlib.closing(sqlite3.connect(old_databases[table])) as conn:
        conn.execute(insert, partial)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, empty)


def test_one_ballot_per_person_and_award_is_still_enforced(old_databases):
    initialize_databases()

    with contextlib.closing(sqlite3.connect(old_databases["hma_votes"])) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO hma_votes VALUES (1, 2026, 'soty', 'X', 'Y', 'Z', NULL)")


def test_a_copy_of_the_old_database_is_saved(old_databases):
    initialize_databases()

    backup = old_databases["hma_votes"].with_name("hmas.db.before-partial-ballots")
    assert _rows(backup, "hma_votes") == HMA_BALLOTS


def test_an_earlier_copy_is_not_overwritten(old_databases):
    backup = old_databases["hma_votes"].with_name("hmas.db.before-partial-ballots")
    backup.write_bytes(b"earlier copy")

    initialize_databases()

    assert backup.read_bytes() == b"earlier copy"


def test_a_current_database_is_left_alone(databases):
    paths = databases(Database.HMAS)

    initialize_databases()

    assert not paths[Database.HMAS].with_name("hmas.db.before-partial-ballots").exists()


def test_a_database_without_the_table_is_left_alone(tmp_path):
    path = tmp_path / "hmas.db"
    sqlite3.connect(path).close()

    _allow_partial_ballots(str(path), "hma_votes", BALLOT_TABLES[0][2])

    assert list(tmp_path.iterdir()) == [path]


def test_a_failed_rebuild_changes_nothing(old_databases):
    path = old_databases["hma_votes"]

    with pytest.raises(sqlite3.OperationalError):
        _allow_partial_ballots(str(path), "hma_votes", "CREATE TABLE broken (")

    assert _rows(path, "hma_votes") == HMA_BALLOTS


def test_a_rebuild_that_would_lose_ballots_changes_nothing(old_databases):
    path = old_databases["hma_votes"]
    # A definition that quietly skips someone's second award stands in for anything that could lose a ballot
    lossy = BALLOT_TABLES[0][2].replace("PRIMARY KEY (user_id, award_year, category_id)",
                                        "PRIMARY KEY (user_id, award_year) ON CONFLICT IGNORE")

    with pytest.raises(sqlite3.IntegrityError, match="copied 2 of 3 ballots"):
        _allow_partial_ballots(str(path), "hma_votes", lossy)

    assert _rows(path, "hma_votes") == HMA_BALLOTS


def test_a_failure_is_reported_and_startup_carries_on(databases, monkeypatch, caplog):
    databases(Database.HMAS)

    def broken(*_):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr("db.initialize._allow_partial_ballots", broken)

    with caplog.at_level(logging.ERROR, logger="iu-bot"):
        initialize_databases()

    assert "Failed to update the hma_votes table" in caplog.text
