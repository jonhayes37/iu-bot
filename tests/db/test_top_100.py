"""Tests for the final Top 100s in db/top_songs.py."""

import sqlite3

import pytest

from config import Database
from db.top_songs import ChartSong, get_top_100_songs, save_top_100
from utils.nominees import NomineeArtists


@pytest.fixture(autouse=True)
def _top_songs_database(databases):
    databases(Database.TOP_SONGS)


def _song(place, artist="IVE", title="Odd", year=2026, points=50, related=()):
    return ChartSong(year, place, artist, title, points, NomineeArtists((artist,), tuple(related)))


def test_rankings_come_back_newest_first_and_in_order():
    dayoung = ChartSong(2025, 1, "Dayoung (WJSN) & XG", "Body", None, NomineeArtists(("Dayoung", "XG"), ("WJSN",)))
    songs = [_song(1), _song(2, "XG", "Gala")]

    assert save_top_100(2025, [dayoung]) is False
    assert save_top_100(2026, songs[::-1]) is False

    assert get_top_100_songs() == [*songs, dayoung]


def test_saving_again_replaces_only_that_year(query):
    save_top_100(2025, [_song(1, year=2025)])
    save_top_100(2026, [_song(1), _song(2, "Yeji", "River", related=["Itzy"])])

    assert save_top_100(2026, [_song(1, "XG", "Gala")]) is True

    assert [(song.year, song.artist) for song in get_top_100_songs()] == [(2026, "XG"), (2025, "IVE")]
    assert [row["artist"] for row in query(Database.TOP_SONGS, "SELECT artist FROM eoy_top_100_artists ORDER BY 1")
            ] == ["IVE", "XG"]


def test_a_failed_save_keeps_the_earlier_ranking():
    save_top_100(2026, [_song(1)])

    with pytest.raises(sqlite3.IntegrityError):
        save_top_100(2026, [_song(1, "XG"), _song(1, "BTS")])

    assert get_top_100_songs() == [_song(1)]


def test_an_artist_who_is_also_the_group_counts_once():
    save_top_100(2026, [_song(1, related=["IVE"])])

    assert get_top_100_songs()[0].artists == NomineeArtists(("IVE",))
