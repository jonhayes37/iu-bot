"""Tests for hma_nominee_artists: who each nominee counts for."""

import sqlite3

import pytest

from config import Database
from db.hmas import NomineeCredit, get_active_hma_categories, get_nominee_credits, set_final_nominees
from utils.nominees import NomineeArtists

RETIRED = {"best_soloist", "rookie", "least_bad_label", "music_show_win", "golden_cover", "your_idol_cover"}
YEJI = "Yeji (Itzy) - River"
YEJI_ARTISTS = NomineeArtists(("Yeji",), ("Itzy",))


@pytest.fixture(autouse=True)
def _hmas_database(databases):
    databases(Database.HMAS)


def test_retired_awards_exist_but_are_not_offered(query):
    stored = {row["category_id"] for row in query(Database.HMAS, "SELECT * FROM hma_categories WHERE is_active = 0")}

    assert stored == RETIRED
    assert not RETIRED & {category["category_id"] for category in get_active_hma_categories()}


class TestNomineeCredits:
    """Saved with the nominees, and replaced with them."""

    def test_saved_and_read_back(self):
        set_final_nominees(2026, "best_dance_cover", [YEJI, "IVE - Genie"], {YEJI: YEJI_ARTISTS})

        assert get_nominee_credits() == [NomineeCredit(2026, "best_dance_cover", YEJI, YEJI_ARTISTS)]

    def test_setting_the_nominees_again_replaces_them(self):
        set_final_nominees(2026, "best_dance_cover", [YEJI], {YEJI: YEJI_ARTISTS})

        set_final_nominees(2026, "best_dance_cover", [YEJI], {YEJI: NomineeArtists(("Yeji",))})

        assert get_nominee_credits() == [NomineeCredit(2026, "best_dance_cover", YEJI, NomineeArtists(("Yeji",)))]

    def test_an_unknown_relation_is_refused(self, execute):
        set_final_nominees(2026, "best_dance_cover", [YEJI])

        with pytest.raises(sqlite3.IntegrityError):
            execute(Database.HMAS,
                    "INSERT INTO hma_nominee_artists VALUES (2026, 'best_dance_cover', ?, 'X', 'friend')", YEJI)
