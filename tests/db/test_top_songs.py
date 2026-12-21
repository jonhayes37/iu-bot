"""Tests for db/top_songs.py

Every function works on the awards year it is given (the year of the hub that asked).
"""

from unittest.mock import Mock

import pytest

from config import Database
from db.connection import db_connection
from db.top_songs import get_all_top_songs, get_user_top_songs, save_top_songs


@pytest.fixture(autouse=True)
def _top_songs_database(databases):
    databases(Database.TOP_SONGS)


def _save(user_id=1, username="jo", t25="raw25", hms="rawhm", year=2026):
    save_top_songs(year, user_id, username, t25, f"clean {t25}", "u1,u2", hms, f"clean {hms}", "u3")


def test_saved_submission_is_stored_in_full_for_the_year(query):
    _save(user_id=5, username="jo")

    row = query(Database.TOP_SONGS, "SELECT * FROM eoy_top_songs")[0]
    assert (row["user_id"], row["award_year"], row["username"]) == (5, 2026, "jo")
    assert (row["top_25_raw"], row["top_25_clean"], row["top_25_urls"]) == ("raw25", "clean raw25", "u1,u2")
    assert (row["hms_raw"], row["hms_clean"], row["hms_urls"]) == ("rawhm", "clean rawhm", "u3")


def test_saving_again_replaces_the_users_submission(query):
    _save(t25="first")

    _save(t25="second")

    rows = query(Database.TOP_SONGS, "SELECT top_25_raw FROM eoy_top_songs")
    assert [row["top_25_raw"] for row in rows] == ["second"]


def test_the_same_user_can_submit_in_different_years(query):
    _save(t25="this year")

    _save(t25="next year", year=2027)

    assert len(query(Database.TOP_SONGS, "SELECT * FROM eoy_top_songs")) == 2


class TestGetUserTopSongs:
    """Pre-fills the form with what the user sent last time."""

    def test_none_when_they_have_not_submitted(self):
        assert get_user_top_songs(2026, 1) is None

    def test_returns_only_the_raw_text(self):
        _save(t25="my list", hms="my mentions")

        assert get_user_top_songs(2026, 1) == {"top_25_raw": "my list", "hms_raw": "my mentions"}

    def test_another_years_submission_is_not_returned(self):
        _save(year=2025)

        assert get_user_top_songs(2026, 1) is None

    def test_other_users_are_not_returned(self):
        _save(user_id=2)

        assert get_user_top_songs(2026, 1) is None


class TestGetAllTopSongs:
    """The export for one awards year."""

    def test_empty(self):
        assert get_all_top_songs(2026) == []

    def test_returns_every_submission_for_the_year_as_dicts(self):
        _save(user_id=1, username="a")
        _save(user_id=2, username="b")

        rows = get_all_top_songs(2026)

        assert sorted(row["username"] for row in rows) == ["a", "b"]
        assert rows[0]["top_25_clean"].startswith("clean")

    def test_other_years_are_left_out(self):
        _save(user_id=1, year=2025)
        _save(user_id=2)

        assert [row["user_id"] for row in get_all_top_songs(2026)] == [2]


class TestSongRows:
    """Each saved list is also kept as one row per song, for statistics."""

    @pytest.fixture(name="songs")
    def _songs(self, query):
        def songs(user_id=1, year=2026):
            rows = query(Database.TOP_SONGS, """
                SELECT section, position, artist, title FROM eoy_list_songs
                WHERE user_id = ? AND award_year = ? ORDER BY section DESC, position
            """, user_id, year)
            return [tuple(row) for row in rows]
        return songs

    @staticmethod
    def _submit(top_25, hms="", user_id=1, year=2026):
        save_top_songs(year, user_id, "jo", "raw", top_25, "", "raw", hms, "")

    def test_both_lists_are_split_into_songs(self, songs):
        self._submit("1. IVE // Heya\n2. IU ft. Suga // Eight", "1. XG // Gala")

        assert songs() == [("top_25", 1, "IVE", "Heya"), ("top_25", 2, "IU", "Eight"),
                           ("honourable_mention", 1, "XG", "Gala")]

    def test_a_line_without_a_separator_is_kept_without_an_artist(self, songs):
        self._submit("1. something")

        assert songs() == [("top_25", 1, None, "something")]

    def test_submitting_again_replaces_the_songs(self, songs):
        self._submit("1. IVE // Heya\n2. XG // Gala")

        self._submit("1. IVE // Kitsch")

        assert songs() == [("top_25", 1, "IVE", "Kitsch")]

    def test_the_most_used_spelling_so_far_is_used(self, songs):
        self._submit("1. StayC // Bebe", user_id=1, year=2024)
        self._submit("1. StayC // Bebe", user_id=2, year=2024)

        self._submit("1. STAYC // BEBE\n2. STAYC // New One", user_id=3)

        assert songs(user_id=3) == [("top_25", 1, "StayC", "Bebe"), ("top_25", 2, "StayC", "New One")]

    def test_deleting_a_list_deletes_its_songs(self, songs):
        self._submit("1. IVE // Heya")

        with db_connection(Database.TOP_SONGS) as conn:
            conn.execute("DELETE FROM eoy_top_songs")

        assert songs() == []

    def test_a_failed_save_keeps_the_earlier_list_and_songs(self, songs, monkeypatch):
        self._submit("1. IVE // Heya")
        monkeypatch.setattr("db.top_songs.split_song", Mock(side_effect=ValueError("boom")))

        with pytest.raises(ValueError):
            self._submit("1. IVE // Kitsch")

        assert songs() == [("top_25", 1, "IVE", "Heya")]
        assert get_all_top_songs(2026)[0]["top_25_clean"] == "1. IVE // Heya"
