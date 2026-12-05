"""Tests for ui/eoy_voting.py: the end of year voting hub and the ranked ballots."""

from unittest import mock

import discord
import pytest

from config import Database
from db.hall_of_fame import get_user_hof_vote, save_hof_vote, set_hof_final_nominees
from db.hmas import get_user_hma_votes, remove_category, save_hma_vote, set_final_nominees
from ui.base import DATABASE_ERROR
from ui.eoy_voting import (
    EOYVotingHub, HallOfFameVoteButton, HMABallotView, HMACategoryDropdown, HMACategorySelectView, HMAVoteButton,
    HoFVotingView
)
from testsupport.ui import button_labels, choose, match_custom_id, rank

NOMINEES = ["BTS", "IU", "EXO", "Big Bang"]
CATEGORY_LIST_MESSAGE = "**HallyU Music Awards Ballot**\nCategories marked with ⏰ need your vote. ✅ are completed!"


@pytest.fixture(autouse=True)
def _databases(databases, frozen_time):
    databases(Database.HMAS, Database.HALL_OF_FAME, Database.BOT)
    frozen_time("2026-10-15 12:00:00")


def _selects(view):
    return view.first_select, view.second_select, view.third_select


class TestHallOfFameVoteButton:
    """Opens the Hall of Fame ballot once nominees are set."""

    async def test_the_button_carries_the_year(self, interaction):
        button = HallOfFameVoteButton(2026)
        rebuilt = await HallOfFameVoteButton.from_custom_id(
            interaction, mock.Mock(), match_custom_id(HallOfFameVoteButton, "btn_vote_hof_2025"))

        assert (button.item.custom_id, button.item.label) == ("btn_vote_hof_2026", "2026 HallyU Hall of Fame")
        assert rebuilt.year == 2025

    @pytest.mark.parametrize("nominees", [[], ["BTS"], ["BTS", "IU"]])
    async def test_fewer_than_three_nominees_means_voting_has_not_started(self, interaction, nominees):
        set_hof_final_nominees(2026, nominees)

        await HallOfFameVoteButton(2026).callback(interaction)

        [reply] = interaction.sent
        assert reply.content == "❌ Voting hasn't started yet! The nominees are still being populated."
        assert reply.ephemeral and "view" not in reply.kwargs

    async def test_opens_a_private_ballot_listing_the_nominees(self, interaction):
        set_hof_final_nominees(2026, NOMINEES)

        await HallOfFameVoteButton(2026).callback(interaction)

        [reply] = interaction.sent
        assert reply.content == "**2026 HallyU Hall of Fame Ballot**\nSelect your top 3 choices below:"
        assert reply.ephemeral
        view = reply.kwargs["view"]
        assert isinstance(view, HoFVotingView)
        assert [o.value for o in view.first_select.options] == sorted(NOMINEES, key=str.casefold)

    async def test_an_earlier_vote_is_preselected(self, interaction):
        set_hof_final_nominees(2026, NOMINEES)
        save_hof_vote(2026, interaction.user.id, "IU", "BTS", "EXO")

        await HallOfFameVoteButton(2026).callback(interaction)

        view = interaction.sent[0].kwargs["view"]
        assert view.choices == ["IU", "BTS", "EXO"]

    async def test_a_database_failure_is_reported(self, interaction, execute):
        execute(Database.HALL_OF_FAME, "DROP TABLE hof_official_nominees")

        await HallOfFameVoteButton(2026).callback(interaction)

        assert interaction.sent[0].content == DATABASE_ERROR


class TestHMAVoteButton:
    """Opens the HMA category picker."""

    async def test_the_button_carries_the_year(self, interaction):
        button = HMAVoteButton(2026)
        rebuilt = await HMAVoteButton.from_custom_id(
            interaction, mock.Mock(), match_custom_id(HMAVoteButton, "btn_vote_hma_2025"))

        assert (button.item.custom_id, button.item.label) == ("btn_vote_hma_2026", "2026 HallyU Music Awards")
        assert rebuilt.year == 2025

    async def test_opens_the_category_list_privately(self, interaction):
        await HMAVoteButton(2026).callback(interaction)

        [reply] = interaction.sent
        assert reply.content == CATEGORY_LIST_MESSAGE
        assert reply.ephemeral
        assert isinstance(reply.kwargs["view"], HMACategorySelectView)


async def test_the_voting_hub_holds_both_buttons_and_never_times_out():
    hub = EOYVotingHub(2026)

    assert hub.timeout is None
    assert button_labels(hub) == ["2026 HallyU Hall of Fame", "2026 HallyU Music Awards"]


async def test_both_voting_buttons_are_blue():
    hub = EOYVotingHub(2026)

    assert [child.item.style for child in hub.children] == [discord.ButtonStyle.primary] * 2


def _offered(view):
    """The nominees each menu offers, 1st to 3rd."""
    return [[o.value for o in select.options] for select in _selects(view)]


def _defaults(view):
    return [[o.value for o in select.options if o.default] for select in _selects(view)]


EARLIER = {"first_choice": "IU", "second_choice": "BTS", "third_choice": "EXO"}


class TestRankedMenus:
    """Both ballots: a nominee chosen in one menu is taken out of the other two."""

    @pytest.fixture(name="ballot", params=["hof", "hma"])
    def _ballot(self, request):
        def make(existing=None, nominees=None):
            nominees = nominees or NOMINEES
            if request.param == "hof":
                return HoFVotingView(2026, nominees, existing)
            return HMABallotView(2026, 5, "soty", "Song of the Year", nominees, existing)
        return make

    async def test_a_new_voter_is_offered_every_nominee_in_every_menu_with_nothing_chosen(self, ballot):
        view = ballot()

        assert _offered(view) == [NOMINEES] * 3
        assert _defaults(view) == [[], [], []]
        assert [s.placeholder for s in _selects(view)] == [
            "🥇 1st Choice (3 Points)", "🥈 2nd Choice (2 Points)", "🥉 3rd Choice (1 Point)"]

    async def test_choosing_a_1st_place_takes_it_out_of_the_2nd_and_3rd_menus(self, ballot, interaction):
        view = ballot()
        choose(view.first_select, "IU")

        await view.first_select.callback(interaction)

        assert _offered(view) == [NOMINEES, ["BTS", "EXO", "Big Bang"], ["BTS", "EXO", "Big Bang"]]
        assert _defaults(view) == [["IU"], [], []]
        [reply] = interaction.sent
        assert reply.via == "edit" and reply.kwargs["view"] is view

    async def test_each_menu_offers_only_what_the_other_two_have_not_taken(self, ballot):
        view = await rank(ballot(), "IU", "BTS", "EXO")

        assert _offered(view) == [["IU", "Big Bang"], ["BTS", "Big Bang"], ["EXO", "Big Bang"]]
        assert _defaults(view) == [["IU"], ["BTS"], ["EXO"]]

    async def test_changing_a_choice_gives_the_old_one_back_to_the_other_menus(self, ballot):
        view = await rank(ballot(), "IU", "BTS")

        await rank(view, "EXO")

        assert _offered(view)[1] == ["BTS", "IU", "Big Bang"]
        assert _offered(view)[2] == ["IU", "Big Bang"]

    async def test_an_earlier_vote_is_chosen_and_kept_apart_when_the_ballot_opens(self, ballot):
        view = ballot(EARLIER)

        assert view.choices == ["IU", "BTS", "EXO"]
        assert _defaults(view) == [["IU"], ["BTS"], ["EXO"]]
        assert _offered(view) == [["IU", "Big Bang"], ["BTS", "Big Bang"], ["EXO", "Big Bang"]]

    async def test_an_earlier_choice_that_is_no_longer_a_nominee_must_be_made_again(self, ballot):
        view = ballot(EARLIER, nominees=["IU", "BTS", "ZEROBASEONE", "Big Bang"])

        assert view.choices == ["IU", "BTS", None]
        assert _offered(view)[2] == ["ZEROBASEONE", "Big Bang"]


class TestHoFVotingView:
    """Submitting the three-choice Hall of Fame ballot."""

    async def test_a_complete_ballot_is_saved_and_shown_back_in_place_of_the_instructions(self, interaction):
        view = await rank(HoFVotingView(2026, NOMINEES), "IU", "BTS", "EXO")

        await view.btn_submit.callback(interaction)

        assert get_user_hof_vote(2026, interaction.user.id) == EARLIER
        [reply] = interaction.sent
        assert reply.via == "edit" and reply.kwargs["view"] is None
        assert reply.content == ("✅ **Your 2026 HallyU Hall of Fame ballot is saved!** To change it, press the "
                                 "Hall of Fame button again before voting closes.")
        assert reply.embed.title == "🏛️ 2026 Hall of Fame Ballot Secured!"
        assert [(f.name, f.value) for f in reply.embed.fields] == [
            ("🥇 1st Choice", "IU"), ("🥈 2nd Choice", "BTS"), ("🥉 3rd Choice", "EXO")]

    async def test_an_incomplete_ballot_is_refused(self, interaction):
        view = await rank(HoFVotingView(2026, NOMINEES), "IU")

        await view.btn_submit.callback(interaction)

        [reply] = interaction.sent
        assert reply.content == "❌ **Incomplete Ballot:** You must select a 1st, 2nd, and 3rd choice."
        assert reply.ephemeral
        assert get_user_hof_vote(2026, interaction.user.id) is None

    async def test_voting_for_the_same_nominee_twice_is_still_refused(self, interaction):
        # The menus prevent it, so this only guards against a stale menu
        view = HoFVotingView(2026, NOMINEES)
        view.choices = ["IU", "IU", "EXO"]

        await view.btn_submit.callback(interaction)

        assert interaction.sent[0].content.startswith("❌ **Invalid Ballot:** You cannot vote for the same nominee")
        assert get_user_hof_vote(2026, interaction.user.id) is None

    async def test_unchanged_menus_keep_the_earlier_choices(self, interaction):
        view = await rank(HoFVotingView(2026, NOMINEES, EARLIER), "IU", "Big Bang")

        await view.btn_submit.callback(interaction)

        assert get_user_hof_vote(2026, interaction.user.id) == {
            "first_choice": "IU", "second_choice": "Big Bang", "third_choice": "EXO"}

    async def test_a_database_failure_is_reported_and_nothing_is_saved(self, interaction, execute):
        execute(Database.HALL_OF_FAME, "DROP TABLE hall_of_fame_votes")
        view = await rank(HoFVotingView(2026, NOMINEES), "IU", "BTS", "EXO")

        with pytest.raises(Exception) as caught:
            await view.btn_submit.callback(interaction)
        await view.on_error(interaction, caught.value, view.btn_submit)

        assert interaction.sent[0].content == DATABASE_ERROR


class TestHMABallotView:
    """The ballot for a single HMA category, which returns to the category list."""

    @staticmethod
    def _view(existing=None, user_id=5):
        return HMABallotView(2026, user_id, "soty", "Song of the Year", NOMINEES, existing)

    async def test_has_save_and_back_buttons(self):
        assert button_labels(self._view()) == ["Save Vote", "Back to Categories"]

    async def test_saving_stores_the_vote_and_returns_to_the_category_list(self, interaction):
        view = await rank(self._view(user_id=interaction.user.id), "IU", "BTS", "EXO")

        await view.btn_save.callback(interaction)

        assert get_user_hma_votes(2026, interaction.user.id)["soty"]["first_choice"] == "IU"
        [reply] = interaction.sent
        assert reply.via == "edit"
        assert reply.content == ("✅ Saved vote for **Song of the Year**!\n\n**HallyU Music Awards Ballot**\n"
                                 "Select your next category:")
        assert isinstance(reply.kwargs["view"], HMACategorySelectView)

    async def test_the_category_list_after_saving_shows_it_as_done(self, interaction):
        view = await rank(self._view(user_id=interaction.user.id), "IU", "BTS", "EXO")

        await view.btn_save.callback(interaction)

        options = {o.value: o.emoji.name for d in interaction.sent[0].kwargs["view"].children for o in d.options}
        assert options["soty"] == "✅"
        assert options["aoty"] == "⏰"

    async def test_an_incomplete_vote_is_refused(self, interaction):
        view = await rank(self._view(), "IU")

        await view.btn_save.callback(interaction)

        assert interaction.sent[0].content == "❌ **Incomplete:** Select a 1st, 2nd, and 3rd choice."
        assert get_user_hma_votes(2026, interaction.user.id) == {}

    async def test_a_duplicate_choice_is_still_refused(self, interaction):
        view = self._view()
        view.choices = ["IU", "IU", "EXO"]

        await view.btn_save.callback(interaction)

        assert interaction.sent[0].content == "❌ **Duplicate:** You cannot vote for the same nominee more than once."
        assert get_user_hma_votes(2026, interaction.user.id) == {}

    async def test_unchanged_menus_keep_the_earlier_choices(self, interaction):
        view = await rank(self._view(EARLIER), "IU", "BTS", "Big Bang")

        await view.btn_save.callback(interaction)

        vote = get_user_hma_votes(2026, interaction.user.id)["soty"]
        assert (vote["first_choice"], vote["second_choice"], vote["third_choice"]) == ("IU", "BTS", "Big Bang")

    async def test_going_back_saves_nothing(self, interaction):
        view = await rank(self._view(), "IU", "BTS", "EXO")

        await view.btn_back.callback(interaction)

        [reply] = interaction.sent
        assert reply.via == "edit" and reply.content == CATEGORY_LIST_MESSAGE
        assert isinstance(reply.kwargs["view"], HMACategorySelectView)
        assert get_user_hma_votes(2026, interaction.user.id) == {}


class TestHMACategorySelectView:
    """The category picker: unvoted categories first, in menus of at most 25."""

    async def test_every_category_is_offered_unvoted_first_with_their_status(self, interaction):
        save_hma_vote(2026, interaction.user.id, "soty", "A", "B", "C")

        view = HMACategorySelectView(2026, interaction.user.id)

        options = [o for dropdown in view.children for o in dropdown.options]
        marks = [o.emoji.name for o in options]
        assert marks == sorted(marks, key=lambda mark: mark != "⏰")      # every ⏰ before every ✅
        assert marks.count("✅") == 1
        assert next(o for o in options if o.value == "soty").emoji.name == "✅"

    async def test_menus_are_split_into_groups_of_25(self, interaction):
        view = HMACategorySelectView(2026, interaction.user.id)

        sizes = [len(dropdown.options) for dropdown in view.children]

        assert all(isinstance(d, HMACategoryDropdown) for d in view.children)
        assert max(sizes) == 25 and sum(sizes) > 25 and len(sizes) == 2

    async def test_long_category_names_are_shortened_to_fit(self, interaction, execute):
        execute(Database.HMAS, "INSERT INTO hma_categories (category_id, family_id, name) VALUES ('long', 'fun', ?)",
                "x" * 150)

        view = HMACategorySelectView(2026, interaction.user.id)

        long_option = next(o for d in view.children for o in d.options if o.value == "long")
        assert len(long_option.label) == 95

    async def test_removed_categories_are_not_on_the_ballot(self, interaction):
        remove_category("best_band")

        view = HMACategorySelectView(2026, interaction.user.id)

        offered = [o.value for d in view.children for o in d.options]
        assert "best_band" not in offered and "soty" in offered

    async def test_votes_from_other_members_do_not_count(self, interaction):
        save_hma_vote(2026, 999, "soty", "A", "B", "C")

        view = HMACategorySelectView(2026, interaction.user.id)

        assert "✅" not in [o.emoji.name for d in view.children for o in d.options]


class TestHMACategoryDropdown:
    """Choosing a category opens its ballot, if its final nominees are ready."""

    @staticmethod
    def _dropdown(user_id):
        options = [discord.SelectOption(label="Song of the Year", value="soty"),
                   discord.SelectOption(label="Album of the Year", value="aoty")]
        return HMACategoryDropdown(options, 2026, user_id)

    async def test_a_category_without_enough_nominees_is_not_ready(self, interaction):
        dropdown = self._dropdown(interaction.user.id)
        choose(dropdown, "soty")
        set_final_nominees(2026, "soty", ["A", "B"])

        await dropdown.callback(interaction)

        [reply] = interaction.sent
        assert reply.content == "❌ Final nominees for **Song of the Year** are not available yet!"
        assert reply.ephemeral

    async def test_a_ready_category_opens_its_ballot_in_place(self, interaction):
        set_final_nominees(2026, "soty", ["A", "B", "C", "D"])
        dropdown = self._dropdown(interaction.user.id)
        choose(dropdown, "soty")

        await dropdown.callback(interaction)

        [reply] = interaction.sent
        assert reply.via == "edit"
        assert reply.content == "**Song of the Year**\nSelect your top 3 choices:"
        ballot = reply.kwargs["view"]
        assert isinstance(ballot, HMABallotView)
        assert (ballot.category_id, ballot.category_name) == ("soty", "Song of the Year")
        assert [o.value for o in ballot.first_select.options] == ["A", "B", "C", "D"]

    async def test_an_earlier_vote_in_the_category_is_preselected(self, interaction):
        set_final_nominees(2026, "soty", ["A", "B", "C", "D"])
        save_hma_vote(2026, interaction.user.id, "soty", "B", "C", "D")
        dropdown = self._dropdown(interaction.user.id)
        choose(dropdown, "soty")

        await dropdown.callback(interaction)

        ballot = interaction.sent[0].kwargs["view"]
        assert ballot.choices == ["B", "C", "D"]


@pytest.mark.parametrize("make_view", [
    lambda: HoFVotingView(2026, NOMINEES),
    lambda: HMABallotView(2026, 5, "soty", "Song of the Year", NOMINEES),
    lambda: HMACategorySelectView(2026, 5),
], ids=["hall of fame", "hma ballot", "hma categories"])
async def test_ballots_never_expire_so_a_slow_voter_can_still_submit(make_view):
    # An expired view makes Discord show "This interaction failed" and the vote is lost
    assert make_view().timeout is None


class TestVotingInDecember:
    """Voting runs in December, after the awards year has turned over, so it uses the hub's year."""

    @pytest.fixture(autouse=True)
    def _december(self, frozen_time):
        frozen_time("2026-12-05 12:00:00")

    async def test_the_hall_of_fame_ballot_uses_the_hubs_nominees_and_saves_for_its_year(self, interaction):
        set_hof_final_nominees(2026, NOMINEES)
        save_hof_vote(2025, interaction.user.id, "Old", "Older", "Oldest")

        await HallOfFameVoteButton(2026).callback(interaction)
        view = interaction.sent[0].kwargs["view"]
        assert view.choices == [None, None, None]     # last year's ballot isn't offered
        await rank(view, "IU", "BTS", "EXO")
        await view.btn_submit.callback(interaction)

        assert get_user_hof_vote(2026, interaction.user.id)["first_choice"] == "IU"
        assert get_user_hof_vote(2027, interaction.user.id) is None

    async def test_an_hma_vote_uses_the_hubs_nominees_and_saves_for_its_year(self, interaction):
        set_final_nominees(2026, "soty", ["A", "B", "C"])
        dropdown = HMACategoryDropdown([discord.SelectOption(label="Song of the Year", value="soty")],
                                       2026, interaction.user.id)
        choose(dropdown, "soty")

        await dropdown.callback(interaction)
        ballot = await rank(interaction.sent[0].kwargs["view"], "A", "B", "C")
        await ballot.btn_save.callback(interaction)

        assert get_user_hma_votes(2026, interaction.user.id)["soty"]["first_choice"] == "A"
        assert get_user_hma_votes(2027, interaction.user.id) == {}

    async def test_the_category_list_only_ticks_votes_from_the_hubs_year(self, interaction):
        save_hma_vote(2025, interaction.user.id, "soty", "A", "B", "C")
        save_hma_vote(2026, interaction.user.id, "aoty", "A", "B", "C")

        view = HMACategorySelectView(2026, interaction.user.id)

        ticked = [o.value for d in view.children for o in d.options if o.emoji.name == "✅"]
        assert ticked == ["aoty"]
