"""Tests for the hma_winners tables in db/schema/hmas.sql, and the awards retired before the bot."""

import sqlite3

import pytest

from config import Database
from db.connection import db_connection
from db.hmas import get_active_hma_categories

RETIRED = {"best_soloist", "rookie", "least_bad_label", "music_show_win", "golden_cover", "your_idol_cover"}


@pytest.fixture(autouse=True)
def _hmas_database(databases):
    databases(Database.HMAS)


def _win(execute, winner="Yeji (Itzy) - River", category="best_dance_cover"):
    execute(Database.HMAS, "INSERT INTO hma_winners (award_year, category_id, winner_name) VALUES (2021, ?, ?)",
            category, winner)


def _credit(execute, artist, relation):
    execute(Database.HMAS, "INSERT INTO hma_winner_artists VALUES (2021, 'best_dance_cover', ?, ?, ?)",
            "Yeji (Itzy) - River", artist, relation)


def test_retired_awards_exist_but_are_not_offered(query):
    stored = {row["category_id"] for row in query(Database.HMAS, "SELECT * FROM hma_categories WHERE is_active = 0")}

    assert stored == RETIRED
    assert not RETIRED & {category["category_id"] for category in get_active_hma_categories()}


def test_an_award_can_have_two_winners(execute, query):
    _win(execute, "Purple Kiss - Pretty Psycho", "best_b_track")
    _win(execute, "Twice - Queen of Hearts", "best_b_track")

    assert len(query(Database.HMAS, "SELECT * FROM hma_winners WHERE category_id = 'best_b_track'")) == 2


def test_group_wins_can_be_told_apart_from_members_wins(execute, query):
    _win(execute)
    _credit(execute, "Yeji", "credited")
    _credit(execute, "Itzy", "related")

    rows = query(Database.HMAS, "SELECT artist, relation FROM hma_winner_artists ORDER BY artist")
    assert [tuple(row) for row in rows] == [("Itzy", "related"), ("Yeji", "credited")]


def test_an_unknown_relation_is_refused(execute):
    _win(execute)

    with pytest.raises(sqlite3.IntegrityError):
        _credit(execute, "Itzy", "friend")


def test_artists_go_with_their_win(execute, query):
    _win(execute)
    _credit(execute, "Yeji", "credited")

    with db_connection(Database.HMAS) as conn:
        conn.execute("DELETE FROM hma_winners")

    assert not query(Database.HMAS, "SELECT * FROM hma_winner_artists")
