"""Tests for services/end_of_year_winners.py: turning the final ballots into recorded winners."""

import pytest

from config import Database
from db.hall_of_fame import add_hall_of_famer, get_hall_of_famers, save_hof_vote
from db.hmas import Win, get_hma_winners, remove_category, save_hma_vote
from db.top_songs import save_top_songs
from services.end_of_year_winners import Tie, record_winners, settle_tie, winners_text


@pytest.fixture(autouse=True)
def _databases(databases):
    databases(Database.HMAS, Database.HALL_OF_FAME, Database.TOP_SONGS)


def _vote(category, *ballots, year=2026):
    for user_id, ballot in enumerate(ballots, start=1):
        save_hma_vote(year, user_id, category, *ballot)


def _vote_hof(*ballots):
    for user_id, ballot in enumerate(ballots, start=1):
        save_hof_vote(2026, user_id, *ballot)


def _class_of_2026():
    return {inductee.name for inductee in get_hall_of_famers() if inductee.year_inducted == 2026}


class TestHmaWinners:
    """The winner of every award the ballots decide is saved, with the artists it names."""

    def test_no_ballots(self):
        outcome = record_winners(2026)

        assert (outcome.wins, outcome.inductees, outcome.ties) == ([], [], [])

    def test_the_most_points_win(self):
        _vote("soty", ("IVE - Heya", "XG - Gala", "C"), ("IVE - Heya", "C", "XG - Gala"))

        outcome = record_winners(2026)

        assert outcome.wins == [Win("soty", "IVE - Heya", ("IVE",))]
        assert get_hma_winners(2026) == outcome.wins

    def test_a_tie_on_points_says_what_settled_it(self):
        _vote("soty", ("A", "B", "C"), ("D", "B", "A"))    # A and B both have 4 points

        [win] = record_winners(2026).wins

        assert (win.winner, win.tiebreak) == ("A", "Most 1st choices")

    def test_artists_are_spelled_as_in_the_lists(self):
        save_top_songs(2026, 1, "jo", "", "1. StayC // Bebe", "", "", "", "")
        _vote("best_gg", ("STAYC", "B", "C"))

        assert record_winners(2026).wins == [Win("best_gg", "STAYC", ("StayC",))]

    def test_a_sub_unit_counts_as_one_act(self):
        _vote("best_subunit", ("Red Velvet - Irene & Seulgi", "B", "C"))

        assert record_winners(2026).wins[0].artists == ("Irene & Seulgi",)

    def test_a_category_removed_from_the_awards_is_left_out(self):
        _vote("best_ost", ("A", "B", "C"))
        remove_category("best_ost")

        assert not record_winners(2026).wins

    def test_running_again_keeps_the_first_result(self):
        _vote("soty", ("A", "B", "C"))
        record_winners(2026)
        _vote("soty", ("B", "A", "C"))

        assert not record_winners(2026).wins
        assert [win.winner for win in get_hma_winners(2026)] == ["A"]


class TestTies:
    """Nominees level on every count are left for somebody to settle."""

    def _tied(self):
        _vote("soty", ("A", "B", "C"), ("B", "A", "C"))
        [tie] = record_winners(2026).ties
        return tie

    def test_a_full_tie_is_returned_and_not_saved(self):
        assert self._tied() == Tie("Song of the Year", ("A", "B"), 2, "soty")
        assert not get_hma_winners(2026)

    def test_one_winner_can_be_chosen(self):
        assert settle_tie(2026, self._tied(), ["B"])

        assert get_hma_winners(2026) == [Win("soty", "B", ("B",), "Tiebreaker")]
        assert not record_winners(2026).ties

    def test_the_award_can_be_shared(self):
        assert settle_tie(2026, self._tied(), ["A", "B"])

        assert [(win.winner, win.tiebreak) for win in get_hma_winners(2026)] == [
            ("A", "Shared: tied on every count"), ("B", "Shared: tied on every count")]

    def test_a_settled_tie_is_not_changed(self):
        tie = self._tied()
        settle_tie(2026, tie, ["A"])

        assert not settle_tie(2026, tie, ["B"])
        assert [win.winner for win in get_hma_winners(2026)] == ["A"]


class TestHallOfFame:
    """The top 3 of the ballot are inducted."""

    def test_the_top_three_are_inducted(self):
        _vote_hof(("IVE", "XG", "QWER"), ("IVE", "XG", "D"), ("IVE", "QWER", "D"))

        outcome = record_winners(2026)

        assert outcome.inductees == ["IVE", "XG", "QWER"]
        assert _class_of_2026() == {"IVE", "XG", "QWER"}
        assert not outcome.ties

    def _tie_for_third(self):
        """IVE and XG are in; EXO, GOT7 and Apink are level behind them."""
        _vote_hof(("IVE", "XG", "EXO"), ("IVE", "XG", "GOT7"), ("IVE", "XG", "Apink"))

    def test_a_tie_for_the_last_place_waits(self):
        self._tie_for_third()

        outcome = record_winners(2026)

        assert outcome.inductees == ["IVE", "XG"]
        assert outcome.ties == [Tie("HallyU Hall of Fame", ("Apink", "EXO", "GOT7"), 1)]

    def test_settling_it_completes_the_class(self):
        self._tie_for_third()
        [tie] = record_winners(2026).ties

        assert settle_tie(2026, tie, ["EXO"])

        assert _class_of_2026() == {"IVE", "XG", "EXO"}
        assert not record_winners(2026).ties
        assert not settle_tie(2026, tie, ["EXO"])

    def test_a_class_inducted_by_hand_is_left_alone(self):
        self._tie_for_third()
        for name in ("IVE", "XG", "GOT7"):
            add_hall_of_famer(name, 2026)

        outcome = record_winners(2026)

        assert (outcome.inductees, outcome.ties) == ([], [])

    def test_only_the_tied_place_filled_by_hand(self):
        self._tie_for_third()
        add_hall_of_famer("got7", 2026)

        outcome = record_winners(2026)

        assert outcome.inductees == ["IVE", "XG"]
        assert not outcome.ties

    def test_one_of_two_tied_places_filled_by_hand(self):
        _vote_hof(("IVE", "XG", "D"), ("IVE", "EXO", "E"), ("IVE", "GOT7", "F"))
        add_hall_of_famer("EXO", 2026)

        assert record_winners(2026).ties == [Tie("HallyU Hall of Fame", ("GOT7", "XG"), 1)]


class TestWinnersText:
    """The file attached to the close command's reply."""

    def test_empty_when_nothing_is_recorded(self):
        assert winners_text(2026) == ""

    def test_lists_everyone_with_who_the_win_counts_for(self):
        _vote("best_collab", ("Yena ft. Bibi - Smiley", "B", "C"))
        _vote("soty", ("A", "B", "C"), ("B", "A", "C"))
        _vote_hof(("IVE", "XG", "QWER"))
        settle_tie(2026, record_winners(2026).ties[0], ["A"])

        assert winners_text(2026) == (
            "HallyU Hall of Fame: IVE, QWER, XG\n"
            "Best Collaboration: Yena ft. Bibi - Smiley  [counts for: Yena, Bibi]\n"
            "Song of the Year: A  [counts for: A]  (Tiebreaker)")

    def test_a_win_without_artists(self, execute):
        execute(Database.HMAS, "INSERT INTO hma_winners VALUES (2021, 'least_bad_label', 'P Nation', NULL)")

        assert winners_text(2021).splitlines()[-1] == "least_bad_label: P Nation"
