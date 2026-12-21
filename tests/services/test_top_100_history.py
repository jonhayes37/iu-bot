"""Tests for services/top_100_history.py: past Top 100s as text."""

import pytest

from db.top_songs import ChartSong
from services.top_100_history import (
    LEADERBOARD_SIZE, artist_history, find_artist, leaderboard, matching_artists, number_ones, year_chart, years_of
)
from utils.nominees import parse_song_artists


def _song(year, place, artist, title, points=None):
    return ChartSong(year, place, artist, title, points, parse_song_artists(artist, title))


SONGS = [
    _song(2026, 1, "IVE", "Bang Bang", 125), _song(2026, 2, "Gaeul (IVE)", "Odd", 50), _song(2026, 3, "XG", "Gala", 9),
    _song(2025, 1, "fromis_9", "Like You Better"), _song(2025, 2, "IVE", "XOXZ"),
]


def test_years_are_newest_first():
    assert years_of(SONGS) == [2026, 2025]


def test_artists_are_suggested_by_songs_and_found_by_any_spelling():
    assert matching_artists(SONGS, "") == ["IVE", "fromis_9", "Gaeul", "XG"]
    assert matching_artists(SONGS, "GA") == ["Gaeul"]
    assert find_artist(SONGS, " ive ") == "IVE"
    assert find_artist(SONGS, "aespa") is None


def test_part_of_a_year_with_points_when_they_are_known():
    assert year_chart(SONGS, 2026, 2, 3) == ["`2.` Gaeul (IVE) - Odd · 50", "`3.` XG - Gala · 9"]
    assert year_chart(SONGS, 2025, 1, 1) == ["`1.` fromis\\_9 - Like You Better"]
    assert not year_chart(SONGS, 2025, 26, 50)


def test_number_ones():
    assert number_ones(SONGS) == ["**2026**: IVE - Bang Bang · 125", "**2025**: fromis\\_9 - Like You Better"]


def test_a_groups_history_includes_its_members_songs():
    assert artist_history(SONGS, "IVE") == [
        "🎵 **3 songs** in the Top 100", "🏆 Highest: #1, Bang Bang (2026)", "📈 Best year: 2026 (2 songs)",
        "", "__**2026**__", "`#1` Bang Bang · 125", "`#2` Gaeul (IVE) - Odd · 50",
        "", "__**2025**__", "`#2` XOXZ"]


def test_a_members_history_is_only_their_own():
    assert artist_history(SONGS, "Gaeul") == [
        "🎵 **1 song** in the Top 100", "🏆 Highest: #2, Odd (2026)", "", "__**2026**__", "`#2` Odd · 50"]


def test_an_artists_highest_place_can_be_shared():
    songs = [_song(2026, 4, "IVE", "A"), _song(2025, 4, "IVE", "B")]

    assert artist_history(songs, "IVE")[1:3] == ["🏆 Highest: #4, A (2026) / B (2025)", ""]


def test_the_leaderboard_counts_members_songs_and_shares_places():
    assert leaderboard(SONGS) == [
        "`1.` **IVE**: 3 songs, highest #1", "`2.` **fromis\\_9**: 1 song, highest #1",
        "`2.` **Gaeul**: 1 song, highest #2", "`2.` **XG**: 1 song, highest #3"]


@pytest.mark.parametrize("artists, last", [
    (LEADERBOARD_SIZE, f"`1.` **Act{LEADERBOARD_SIZE:02}**: 1 song, highest #{LEADERBOARD_SIZE}"),
    (LEADERBOARD_SIZE + 2, "*2 more with 1 song.*"),
])
def test_a_long_leaderboard_says_how_many_more_are_level(artists, last):
    lines = leaderboard([_song(2026, place, f"Act{place:02}", "Song") for place in range(1, artists + 1)])

    assert lines[-1] == last
