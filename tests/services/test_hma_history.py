"""Tests for services/hma_history.py: past HMA results as text."""

import pytest

from config import Database
from db.hmas import Win, get_past_wins, remove_category, save_hma_vote, save_hma_winners, set_final_nominees
from services.hma_history import (
    artist_history, artist_year, award_history, award_results, find_artist, find_award, matching_artists,
    matching_awards, year_winners, years_of
)
from services.hma_nominee_artists import read_nominees


@pytest.fixture(autouse=True)
def _databases(databases):
    databases(Database.HMAS, Database.TOP_SONGS)


def _award(year, category_id, nominees, winners, *ballots, tiebreak=None):
    """One award with its nominees, recorded winners and ballots, as the bot saves them."""
    set_final_nominees(year, category_id, nominees, read_nominees(year, category_id, nominees).artists)
    for user_id, ballot in enumerate(ballots, start=1):
        save_hma_vote(year, user_id, category_id, *ballot)
    save_hma_winners(year, [Win(category_id, winner, tiebreak) for winner in winners])


@pytest.fixture(name="wins")
def _wins():
    """IVE wins in 2025 and 2026, once through Gaeul; aespa wins once; XG is only nominated."""
    _award(2025, "soty", ["IVE - Rebel Heart", "XG - Gala"], ["IVE - Rebel Heart"])
    _award(2026, "aroty", ["IVE", "XG"], ["IVE"])
    _award(2026, "best_b_track", ["Gaeul (IVE) - Odd", "XG - Hypnotize"], ["Gaeul (IVE) - Odd"])
    _award(2026, "soty", ["aespa - Lemonade", "IVE - BANG BANG"], ["aespa - Lemonade"])
    return get_past_wins()


class TestFinding:
    """What the options accept and suggest."""

    def test_only_years_with_winners_newest_first(self, wins):
        set_final_nominees(2027, "soty", ["A", "B", "C"])

        assert years_of(wins) == years_of(get_past_wins()) == [2026, 2025]

    def test_awards_are_suggested_by_family_and_found_by_name_or_id(self, wins):
        assert matching_awards(wins, "") == [
            ("aroty", "Artist of the Year"), ("soty", "Song of the Year"), ("best_b_track", "Best B-Track")]
        assert matching_awards(wins, " SONG ") == matching_awards(wins, "soty") == [("soty", "Song of the Year")]
        assert find_award(wins, " song of the YEAR ") == find_award(wins, "soty") == "soty"
        assert find_award(wins, "song") is None

    def test_a_retired_award_is_still_there(self, wins):
        remove_category("soty")

        assert get_past_wins() == wins

    def test_artists_are_suggested_by_wins_including_a_groups_members(self, wins):
        assert matching_artists(wins, "") == ["IVE", "aespa", "Gaeul"]
        assert matching_artists(wins, "GA") == ["Gaeul"]

    def test_an_artist_is_found_by_any_spelling_or_nickname(self, wins):
        _award(2026, "best_gg", ["Girls' Generation", "(G)I-DLE"], ["Girls' Generation"])

        assert find_artist(wins, " ive ") == "IVE"
        assert find_artist(wins, "snsd") == "Girls' Generation"
        assert find_artist(wins, "XG") == "XG"              # nominated, never won
        assert find_artist(wins, "Nobody") is None

    def test_an_exact_spelling_comes_first(self, wins):
        set_final_nominees(2026, "best_ost", ["LiSA - A", "Lisa - B"],
                           {f"{name} - {title}": read_nominees(2026, "x", [name]).artists[name]
                            for name, title in (("LiSA", "A"), ("Lisa", "B"))})

        assert (find_artist(wins, "LiSA"), find_artist(wins, "Lisa")) == ("LiSA", "Lisa")


class TestAwardResults:
    """One award in one year, with everybody's points."""

    NOMINEES = ["A", "B", "C", "D"]

    def _lines(self, *ballots, winners=("A",), tiebreak=None):
        _award(2026, "soty", self.NOMINEES, winners, *ballots, tiebreak=tiebreak)
        return award_results(get_past_wins(), "soty", 2026)

    def test_every_nominee_after_their_points(self):
        assert self._lines(("A", "B", "C"), ("A", "C", "B")) == [
            "`[6 pts]` 🏆 **A**", "`[3 pts]` B", "`[3 pts]` C", "`[0 pts]` D"]

    def test_the_points_line_up(self):
        ballots = [("A", "B", None)] * 3 + [("A", "B", "C")]

        assert self._lines(*ballots) == [
            "`[12 pts]` 🏆 **A**", "`[ 8 pts]` B", "`[ 1 pt ]` C", "`[ 0 pts]` D"]

    def test_the_recorded_winner_is_first_whatever_the_ballots_say(self):
        assert self._lines(("B", "A", None))[:2] == ["`[2 pts]` 🏆 **A**", "`[3 pts]` B"]

    def test_a_tie_the_ballots_decided_says_how(self):
        # 4 points each: a 1st and a 3rd against two 2nds
        assert self._lines(("A", "B", "C"), ("D", "B", "A"))[-1] == \
            "*Tied on points, decided by most 1st choices (1 to 0).*"

    @pytest.mark.parametrize("note, text", [
        ("Tiebreak vote", "*Tied on points, decided by a tiebreaker.*"),
        ("Tiebreaker", "*Tied on points, decided by a tiebreaker.*"),
        ("Something else", "*Tied on points.*"),
    ])
    def test_a_tie_the_ballots_did_not_decide(self, note, text):
        assert self._lines(("A", "B", None), ("B", "A", None), tiebreak=note)[-1] == text

    def test_a_shared_award(self):
        assert self._lines(("A", "B", "C"), ("B", "A", "C"), winners=("A", "B")) == [
            "`[5 pts]` 🏆 **A**", "`[5 pts]` 🏆 **B**", "`[2 pts]` C", "`[0 pts]` D",
            "", "*Tied, so the award was shared.*"]

    def test_a_year_without_ballots_lists_the_nominees_only(self):
        assert self._lines()[:4] == ["🏆 **A**", "• B", "• C", "• D"]
        assert self._lines()[-1] == "*The 2026 ballots weren't kept, so there are no points to show.*"

    def test_names_are_not_read_as_formatting(self):
        _award(2026, "best_b_track", ["fromis_9 - *A*", "B", "C"], ["fromis_9 - *A*"])

        assert award_results(get_past_wins(), "best_b_track", 2026)[0] == r"🏆 **fromis\_9 - \*A\***"


def test_the_winners_of_a_year_are_under_their_families(wins):
    assert year_winners(wins, 2026) == [
        "__**Daesang**__", "**Artist of the Year**: IVE", "**Song of the Year**: aespa - Lemonade", "",
        "__**Bonsang**__", "**Best B-Track**: Gaeul (IVE) - Odd"]


def test_an_awards_history_is_newest_first_with_shared_wins_together(wins):
    _award(2024, "soty", ["A", "B", "C"], ["A", "B"])

    assert award_history(get_past_wins(), "soty") == [
        "**2026**: aespa - Lemonade", "**2025**: IVE - Rebel Heart", "**2024**: A / B"]
    assert len(wins) == 4


class TestArtists:
    """What an artist has won, never what they lost."""

    def test_one_year_with_members_wins_named_in_full(self, wins):
        assert artist_year(wins, "IVE", 2026) == ["**Artist of the Year**", "**Best B-Track**: Gaeul (IVE) - Odd"]
        assert artist_year(wins, "IVE", 2025) == ["**Song of the Year**: Rebel Heart"]
        assert not artist_year(wins, "XG", 2026)

    def test_all_time_has_the_totals_first(self, wins):
        assert artist_history(wins, "IVE") == [
            "🏆 **3 wins**: 2 Daesang, 1 Bonsang", "📈 Best year: 2026 (2 wins)",
            "", "__**2026**__", "**Artist of the Year**", "**Best B-Track**: Gaeul (IVE) - Odd",
            "", "__**2025**__", "**Song of the Year**: Rebel Heart"]

    def test_level_best_years_are_all_named(self, wins):
        _award(2025, "aroty", ["IVE", "XG"], ["IVE"])

        assert artist_history(get_past_wins(), "IVE")[1] == "📈 Best year: 2025, 2026 (2 wins each)"
        assert len(wins) == 4

    def test_a_single_win_has_no_best_year(self, wins):
        assert artist_history(wins, "aespa") == [
            "🏆 **1 win**: 1 Daesang", "", "__**2026**__", "**Song of the Year**: Lemonade"]

    def test_no_wins(self, wins):
        assert not artist_history(wins, "XG")
