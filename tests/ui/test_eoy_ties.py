"""Tests for ui/eoy_ties.py: picking who won the ties the ballots can't settle."""

import pytest

from config import Database
from db.hall_of_fame import find_hall_of_famer
from db.hmas import get_hma_winners
from services.end_of_year_winners import Tie, settle_tie
from testsupport.ui import choose
from ui.eoy_ties import MAX_TIES, TiebreakView

SONG = Tie("Song of the Year", ("A", "B"), 2, "soty")
HALL_OF_FAME = Tie("HallyU Hall of Fame", ("Apink", "EXO", "GOT7"), 1)


@pytest.fixture(autouse=True)
def _databases(databases):
    databases(Database.HMAS, Database.HALL_OF_FAME, Database.TOP_SONGS)


def _menus(view):
    return [item for item in view.children if hasattr(item, "options")]


async def _pick(view, interaction, menu, *names):
    select = _menus(view)[menu]
    choose(select, *[option.value for option in select.options if option.label in names])
    await select.callback(interaction)


async def test_an_award_can_be_shared_but_the_hall_of_fame_has_set_places():
    song, hall_of_fame = _menus(TiebreakView(2026, [SONG, HALL_OF_FAME]))

    assert (song.min_values, song.max_values) == (1, 2)
    assert (hall_of_fame.min_values, hall_of_fame.max_values) == (1, 1)
    assert [option.label for option in hall_of_fame.options] == ["Apink", "EXO", "GOT7"]


async def test_no_more_menus_than_a_message_holds():
    assert len(_menus(TiebreakView(2026, [SONG] * 6))) == MAX_TIES


async def test_the_choice_stays_selected(interaction):
    view = TiebreakView(2026, [SONG])

    await _pick(view, interaction, 0, "B")

    assert [option.default for option in _menus(view)[0].options] == [False, True]
    assert interaction.sent[0].via == "edit"
    assert not get_hma_winners(2026)


async def test_saving_records_the_choices_and_leaves_the_rest(interaction):
    view = TiebreakView(2026, [HALL_OF_FAME, SONG])
    await _pick(view, interaction, 0, "EXO")

    await view.btn_save.callback(interaction)

    assert find_hall_of_famer("EXO").year_inducted == 2026
    assert not get_hma_winners(2026)
    assert interaction.sent[-1].content == (
        "✅ **HallyU Hall of Fame**: EXO\n"
        "⏳ **Song of the Year** is still tied. Run `/end-of-year-close` again to settle it.")
    assert interaction.sent[-1].kwargs["view"] is None


async def test_a_tie_settled_meanwhile_is_not_changed(interaction):
    view = TiebreakView(2026, [SONG])
    await _pick(view, interaction, 0, "A", "B")
    settle_tie(2026, SONG, ["A"])

    await view.btn_save.callback(interaction)

    assert "had already been settled" in interaction.sent[-1].content
    assert [win.winner for win in get_hma_winners(2026)] == ["A"]


async def test_nothing_chosen(interaction):
    await TiebreakView(2026, [SONG]).btn_save.callback(interaction)

    assert interaction.sent[0].content == "❌ Choose a winner in at least one menu first."
    assert interaction.sent[0].ephemeral
