"""Tests for hma_nominee_artists: who each nominee counts for, and moving the older winners-only table into it."""

import contextlib
import logging
import sqlite3

import pytest

from config import Database
from db.hmas import NomineeCredit, get_active_hma_categories, get_nominee_credits, set_final_nominees
from db.initialize import _move_winner_artists, initialize_databases
from utils.nominees import NomineeArtists

RETIRED = {"best_soloist", "rookie", "least_bad_label", "music_show_win", "golden_cover", "your_idol_cover"}
YEJI = "Yeji (Itzy) - River"
YEJI_ARTISTS = NomineeArtists(("Yeji",), ("Itzy",))
OLD_TABLE = """
    CREATE TABLE hma_winner_artists (
        award_year INTEGER NOT NULL, category_id TEXT NOT NULL, winner_name TEXT NOT NULL,
        artist TEXT NOT NULL, relation TEXT NOT NULL, PRIMARY KEY (award_year, category_id, winner_name, artist))
"""


@pytest.fixture(name="hmas_path", autouse=True)
def _hmas_path(databases):
    return databases(Database.HMAS)[Database.HMAS]


def test_retired_awards_exist_but_are_not_offered(query):
    stored = {row["category_id"] for row in query(Database.HMAS, "SELECT * FROM hma_categories WHERE is_active = 0")}

    assert stored == RETIRED
    assert not RETIRED & {category["category_id"] for category in get_active_hma_categories()}


class TestNomineeCredits:
    """Saved with the nominees, and replaced with them."""

    def test_saved_and_read_back(self):
        set_final_nominees(2026, "best_dance_cover", [YEJI, "IVE - Genie"], {YEJI: YEJI_ARTISTS})

        assert get_nominee_credits() == [NomineeCredit(2026, "best_dance_cover", YEJI, YEJI_ARTISTS)]

    def test_setting_the_nominees_again_replaces_them(self):
        set_final_nominees(2026, "best_dance_cover", [YEJI], {YEJI: YEJI_ARTISTS})

        set_final_nominees(2026, "best_dance_cover", [YEJI], {YEJI: NomineeArtists(("Yeji",))})

        assert get_nominee_credits() == [NomineeCredit(2026, "best_dance_cover", YEJI, NomineeArtists(("Yeji",)))]

    def test_an_unknown_relation_is_refused(self, execute):
        set_final_nominees(2026, "best_dance_cover", [YEJI])

        with pytest.raises(sqlite3.IntegrityError):
            execute(Database.HMAS,
                    "INSERT INTO hma_nominee_artists VALUES (2026, 'best_dance_cover', ?, 'X', 'friend')", YEJI)


class TestMovingTheWinnersTable:
    """hma_winner_artists held the same rows for winners only."""

    ROWS = [(2021, "best_dance_cover", YEJI, "Itzy", "related"), (2021, "best_dance_cover", YEJI, "Yeji", "credited")]

    def _old_table(self, path, nominees=(YEJI,), rows=None):
        set_final_nominees(2021, "best_dance_cover", list(nominees))
        with contextlib.closing(sqlite3.connect(path)) as conn:
            conn.execute(OLD_TABLE)
            conn.executemany("INSERT INTO hma_winner_artists VALUES (?, ?, ?, ?, ?)", rows or self.ROWS)
            conn.commit()

    @staticmethod
    def _rows(path, table):
        with contextlib.closing(sqlite3.connect(path)) as conn:
            return conn.execute(f"SELECT * FROM {table} ORDER BY artist").fetchall()

    def test_every_row_is_kept_and_the_old_table_goes(self, hmas_path):
        self._old_table(hmas_path)

        initialize_databases()

        assert self._rows(hmas_path, "hma_nominee_artists") == self.ROWS
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            self._rows(hmas_path, "hma_winner_artists")

    def test_a_copy_is_saved_first_and_an_earlier_copy_is_kept(self, hmas_path):
        self._old_table(hmas_path)
        backup = hmas_path.with_name("hmas.db.before-nominee-artists")

        _move_winner_artists(str(hmas_path))
        assert self._rows(backup, "hma_winner_artists") == self.ROWS

        backup.write_bytes(b"earlier copy")
        with contextlib.closing(sqlite3.connect(hmas_path)) as conn:
            conn.execute(OLD_TABLE)
            conn.commit()
        _move_winner_artists(str(hmas_path))
        assert backup.read_bytes() == b"earlier copy"

    def test_rows_already_in_the_new_table_are_fine(self, hmas_path, execute):
        self._old_table(hmas_path)
        execute(Database.HMAS, "INSERT INTO hma_nominee_artists VALUES (?, ?, ?, ?, ?)", *self.ROWS[0])

        initialize_databases()

        assert self._rows(hmas_path, "hma_nominee_artists") == self.ROWS

    def test_a_winner_that_is_not_a_nominee_stops_the_move(self, hmas_path, caplog):
        self._old_table(hmas_path, nominees=("Somebody else",))

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            initialize_databases()

        assert "Failed to move the hma_winner_artists rows" in caplog.text
        assert self._rows(hmas_path, "hma_winner_artists") == self.ROWS
        assert not self._rows(hmas_path, "hma_nominee_artists")

    def test_a_row_that_disagrees_with_the_new_table_stops_the_move(self, hmas_path, execute):
        self._old_table(hmas_path)
        execute(Database.HMAS, "INSERT INTO hma_nominee_artists VALUES (?, ?, ?, 'Itzy', 'credited')",
                *self.ROWS[0][:3])

        with pytest.raises(sqlite3.IntegrityError, match="only 1 of 2 rows would be kept"):
            _move_winner_artists(str(hmas_path))

        assert self._rows(hmas_path, "hma_winner_artists") == self.ROWS

    def test_nothing_to_move(self, hmas_path):
        initialize_databases()

        assert not hmas_path.with_name("hmas.db.before-nominee-artists").exists()
