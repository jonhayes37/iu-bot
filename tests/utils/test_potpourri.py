"""Tests for utils/potpourri.py: event numbers and the order of a playlist."""

import random

import pytest

from config import POTPOURRI_ORDER
from utils.potpourri import is_potpourri, not_in_order, playlist_members, potpourri_number, round_robin

FIRST, SECOND, THIRD = POTPOURRI_ORDER[:3]


@pytest.mark.parametrize("name, potpourri, number", [
    ("K-Potpourri 37", True, 37), ("🎶 K-POTPOURRI #38", True, 38), ("k-potpourri 104: Winter 2027", True, 104),
    ("K-Potpourri", True, None), ("K-Potpourri: Best of 2027", True, None), ("Movie Night 37", False, None),
])
def test_reading_an_event_name(name, potpourri, number):
    assert (is_potpourri(name), potpourri_number(name)) == (potpourri, number)


def test_the_fixed_order_has_each_member_once():
    assert len(set(POTPOURRI_ORDER)) == len(POTPOURRI_ORDER) == 6


def test_members_without_a_fixed_place_are_listed_once_and_unknown_ones_left_out():
    assert not_in_order([7, FIRST, None, 5, 7]) == [7, 5]


def test_members_take_turns_in_the_fixed_order_then_as_given():
    assert playlist_members([7, THIRD, 5, FIRST]) == [FIRST, THIRD, 7, 5]


class TestRoundRobin:
    """Everyone's first picks, then everyone's second, and so on."""

    def test_the_fixed_order_is_kept_in_every_round(self):
        picks = {THIRD: ["c1", "c2"], FIRST: ["a1", "a2"], SECOND: ["b1", "b2"]}

        assert [pick for _, pick in round_robin(picks)] == ["a1", "b1", "c1", "a2", "b2", "c2"]

    def test_someone_who_runs_out_drops_out(self):
        assert round_robin({FIRST: ["a1"], SECOND: ["b1", "b2", "b3"]}) == [
            (FIRST, "a1"), (SECOND, "b1"), (SECOND, "b2"), (SECOND, "b3")]

    @pytest.mark.parametrize("seed", range(5))
    def test_others_go_last_in_one_order_for_the_whole_playlist(self, seed):
        random.seed(seed)
        others = [11, 12, 13, 14]

        members = [user_id for user_id, _ in round_robin({user_id: "xyz" for user_id in [*others, FIRST]})]

        assert members[0] == FIRST and sorted(members[1:5]) == others
        assert members == members[:5] * 3

    def test_the_others_are_shuffled(self):
        random.seed(1)
        orders = {tuple(user_id for user_id, _ in round_robin({11: "x", 12: "x", 13: "x"})) for _ in range(50)}

        assert len(orders) == 6

    def test_no_picks(self):
        assert not round_robin({})
