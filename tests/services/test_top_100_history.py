"""Tests for services/top_100_history.py: past Top 100s as text."""

import pytest

from db.top_songs import ChartSong
from services.top_100_history import (
    LEADERBOARD_SIZE, artist_history, find_artist, leaderboard, matching_artists, number_ones, point_leaders,
    year_chart, years_of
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
    assert year_chart(SONGS, 2026, 2, 3) == ["**2.** [50 pts] Gaeul (IVE) - Odd", "**3.** [9 pts] XG - Gala"]
    assert year_chart(SONGS, 2025, 1, 1) == ["**1.** fromis\\_9 - Like You Better"]
    assert not year_chart(SONGS, 2025, 26, 50)


def test_number_ones():
    assert number_ones(SONGS) == ["**2026**: [125 pts] IVE - Bang Bang", "**2025**: fromis\\_9 - Like You Better"]


def test_a_groups_history_includes_its_members_songs():
    assert artist_history(SONGS, "IVE") == [
        "🎵 **3 songs** in the Top 100", "🏆 Highest: #1, Bang Bang (2026)", "📈 Best year: 2026 (2 songs)",
        "", "__**2026**__", "**1.** [125 pts] Bang Bang", "**2.** [50 pts] Gaeul (IVE) - Odd",
        "", "__**2025**__", "**2.** XOXZ"]


def test_a_members_history_is_only_their_own():
    assert artist_history(SONGS, "Gaeul") == [
        "🎵 **1 song** in the Top 100", "🏆 Highest: #2, Odd (2026)", "", "__**2026**__", "**2.** [50 pts] Odd"]


def test_an_artists_highest_place_can_be_shared():
    songs = [_song(2026, 4, "IVE", "A"), _song(2025, 4, "IVE", "B")]

    assert artist_history(songs, "IVE")[1:3] == ["🏆 Highest: #4, A (2026) / B (2025)", ""]


def test_the_leaderboard_counts_members_songs_and_shares_places():
    assert leaderboard(SONGS) == [
        "**1.** [3 songs] IVE (highest #1)", "**2.** [1 song] fromis\\_9 (highest #1)",
        "**2.** [1 song] Gaeul (highest #2)", "**2.** [1 song] XG (highest #3)"]


@pytest.mark.parametrize("artists, last", [
    (LEADERBOARD_SIZE, f"**1.** [1 song] Act{LEADERBOARD_SIZE:02} (highest #{LEADERBOARD_SIZE})"),
    (LEADERBOARD_SIZE + 2, "*2 more with 1 song.*"),
])
def test_a_long_leaderboard_says_how_many_more_are_level(artists, last):
    lines = leaderboard([_song(2026, place, f"Act{place:02}", "Song") for place in range(1, artists + 1)])

    assert lines[-1] == last


def test_point_leaders_score_each_place_the_same_every_year():
    # IVE: 100 (#1) + 99 (Gaeul's #2) + 99 (#2 in 2025); fromis_9 100; Gaeul 99; XG 98
    assert point_leaders(SONGS) == [
        "**1.** [298 pts] IVE (3 songs)", "**2.** [100 pts] fromis\\_9 (1 song)",
        "**3.** [99 pts] Gaeul (1 song)", "**4.** [98 pts] XG (1 song)"]


def test_level_points_go_to_more_songs_then_the_highest_place():
    songs = [_song(2026, 1, "Solo", "A"), _song(2025, 50, "Pair", "B"), _song(2024, 52, "Pair", "C"),
             _song(2023, 1, "Other", "D"), _song(2022, 3, "Rose (Blackpink) & Bruno Mars", "APT.")]

    assert point_leaders(songs)[:4] == [
        "**1.** [100 pts] Pair (2 songs)", "**1.** [100 pts] Other (1 song)",
        "**1.** [100 pts] Solo (1 song)", "**4.** [98 pts] Blackpink (1 song)"]
    assert "**4.** [98 pts] Bruno Mars (1 song)" in point_leaders(songs)


def test_a_long_points_leaderboard_says_how_many_more_are_level():
    songs = [_song(2026, 50, f"Act{year}", "Song", None) for year in range(LEADERBOARD_SIZE + 3)]

    assert point_leaders(songs)[-1] == "*3 more with 51 pts.*"


def test_a_single_point_is_one_pt():
    assert year_chart([_song(2026, 1, "IVE", "Odd", 1)], 2026, 1, 1) == ["**1.** [1 pt] IVE - Odd"]
