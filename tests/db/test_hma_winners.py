"""Tests for the hma_winners table: official results, which can differ from the ballots."""

import pytest

from config import Database
from db.hmas import Win, get_hma_winners, save_hma_winners


@pytest.fixture(autouse=True)
def _hmas_database(databases):
    databases(Database.HMAS)


def test_an_award_can_have_two_winners():
    shared = [Win("best_b_track", "Purple Kiss - Pretty Psycho", "Shared"),
              Win("best_b_track", "Twice - Queen of Hearts", "Shared")]

    assert save_hma_winners(2022, shared) == shared

    assert get_hma_winners(2022) == shared


def test_an_award_already_decided_is_left_alone():
    save_hma_winners(2022, [Win("soty", "IVE - Love Dive")])

    assert not save_hma_winners(2022, [Win("soty", "Somebody else")])

    assert get_hma_winners(2022) == [Win("soty", "IVE - Love Dive")]
