"""Tests for services/top_100.py: reading the file with a year's final ranking."""

import pytest

from config import Database
from db.hmas import set_final_nominees
from db.top_songs import save_top_100
from services.top_100 import RankingFileError, read_ranking
from utils.nominees import NomineeArtists


@pytest.fixture(autouse=True)
def _databases(databases):
    databases(Database.HMAS, Database.TOP_SONGS)


def _read(*lines, year=2026):
    return read_ranking(year, "\n".join(lines))


@pytest.mark.parametrize("line, artist, title, points", [
    ("1. IVE // Bang Bang | 125", "IVE", "Bang Bang", 125),
    ("#1) IVE // Bang Bang|125 pts", "IVE", "Bang Bang", 125),
    ("  1:  IVE  //  Bang   Bang  ", "IVE", "Bang Bang", None),
    ("1. Just B // 1,2,3&4 | 9 points", "Just B", "1,2,3&4", 9),
    ("1. X // This | That", "X", "This | That", None),
])
def test_a_line_is_read_however_it_is_laid_out(line, artist, title, points):
    [song] = _read(line).songs

    assert (song.year, song.place, song.artist, song.title, song.points) == (2026, 1, artist, title, points)


def test_songs_count_for_the_artists_and_the_groups_in_brackets():
    songs = _read("1. Dayoung (WJSN) // Body", "2. Illit, Katseye & Le Sserafim // Iconic (feat. XG)",
                  "3. Kiss of Life // Sugarcoat (Natty Solo)").songs

    assert [song.artists for song in songs] == [
        NomineeArtists(("Dayoung",), ("WJSN",)), NomineeArtists(("Illit", "Katseye", "Le Sserafim", "XG")),
        NomineeArtists(("Kiss of Life",))]


def test_the_hmas_and_other_years_decide_the_spellings_and_what_to_check():
    set_final_nominees(2025, "best_gg", ["Irene & Seulgi"],
                       {"Irene & Seulgi": NomineeArtists(("Irene & Seulgi",), ("Red Velvet",))})
    save_top_100(2025, _read("1. Yeji (Itzy) // River", year=2025).songs)

    read = _read(*(f"{place}. {song} // {place}" for place, song in enumerate(
        ["Irene & Seulgi (RED VELVET)", "ITZY", "YEJI", "Dayoung (WJSN)"], start=1)))

    assert [song.artists for song in read.songs] == [
        NomineeArtists(("Irene & Seulgi",), ("Red Velvet",)), NomineeArtists(("Itzy",)), NomineeArtists(("Yeji",)),
        NomineeArtists(("Dayoung",), ("WJSN",))]
    assert read.notes == [
        "⚠️ This ranking has 4 songs, not 100.", "🆕 New artist and group: Dayoung → WJSN", "🆕 New artist: Dayoung",
        "⚠️ No group given this time: Yeji (Itzy in 2025)"]


def test_a_group_joined_later_is_not_missing_from_an_earlier_year():
    save_top_100(2026, _read("1. Yeji (Itzy) // River").songs)

    assert not any("No group" in note for note in _read("1. Yeji // Crown", year=2024).notes)


def test_the_ranking_being_replaced_does_not_count_as_an_earlier_one():
    save_top_100(2026, _read("1. Dayoung (WJSN) // Body").songs)

    assert "🆕 New artist: Dayoung" in _read("1. Dayoung (WJSN) // Body").notes


def test_a_full_ranking_with_a_song_twice_is_pointed_out():
    lines = [f"{place}. Act{place} // Song" for place in range(1, 100)]

    assert _read(*lines, "100. ACT7 // song!").notes[0] == (
        "⚠️ In the ranking more than once: Act7 // Song (#7), ACT7 // song! (#100)")


@pytest.mark.parametrize("text, problems", [
    ("", ["The file is empty."]),
    ("IVE // Odd", ["Not like `1. Artist // Title | points`: IVE // Odd"]),
    ("1. IVE - Odd", ["Not like `1. Artist // Title | points`: 1. IVE - Odd"]),
    ("1. IVE // | 5", ["Not like `1. Artist // Title | points`: 1. IVE // | 5"]),
    ("1. A // a\n3. B // b\n3. C // c", ["Expected place 2: 3. B // b"]),
    ("1. A // a\nB\n3. C // c\n3. D // d", [
        "Not like `1. Artist // Title | points`: B", "Expected place 4: 3. D // d"]),
])
def test_every_bad_line_is_named(text, problems):
    with pytest.raises(RankingFileError) as error:
        read_ranking(2026, text)

    assert error.value.problems == problems


def test_a_ranking_has_100_songs_at_most():
    with pytest.raises(RankingFileError, match="It has 101 songs, but a ranking has 100 at most."):
        _read(*(f"{place}. Act{place} // Song" for place in range(1, 102)))
