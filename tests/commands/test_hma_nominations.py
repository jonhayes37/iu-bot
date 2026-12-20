"""Tests for commands/hma_nominations.py: members saving HMA nominations through the year."""

import pytest
from discord import app_commands

from commands.hma_nominations import (
    add_hma_nomination, category_autocomplete, my_hma_nominations, own_nomination_autocomplete,
    remove_hma_nomination
)
from config import Database
from db.bot import close_end_of_year
from db.hmas import get_active_hma_categories, get_user_nomination_entries, get_user_nominations, remove_category
from services.hma_categories import forget_categories, load_categories
from testsupport.fakes import make_interaction, make_member
from ui.hma_nominations import NominationPageModal, nomination_pages

VIDEO = "https://youtu.be/dQw4w9WgXcQ"
MEMBER = 101


@pytest.fixture(autouse=True)
def _setup(databases, frozen_time):
    databases(Database.HMAS, Database.BOT)
    frozen_time("2027-03-15 16:00:00")         # the 2027 awards year


def _member(user_id=MEMBER):
    return make_interaction(user=make_member(user_id))


async def _add(category, nomination, user_id=MEMBER):
    interaction = _member(user_id)
    await add_hma_nomination.callback(interaction, category, nomination)
    [reply] = interaction.sent
    return reply


def _remove_category(category_id):
    """Removes a category as /remove-hma-category does, so the categories held in memory are read again."""
    remove_category(category_id)
    forget_categories()


def _option(command, name):
    return next(p for p in command.parameters if p.name == name)


class TestAddNomination:
    """/add-hma-nomination saves a pick for the awards year it's made in."""

    async def test_saves_it_privately_and_says_where_it_went(self):
        reply = await _add("soty", "IVE - HEYA")

        assert get_user_nominations(2027, MEMBER) == {"soty": ["IVE - HEYA"]}
        assert reply.ephemeral and reply.kwargs["suppress_embeds"]
        assert reply.content.startswith("✅ Saved **IVE - HEYA** in **Song of the Year** for the 2027 HMAs.")
        assert "`/my-hma-nominations`" in reply.content

    async def test_picks_in_a_category_build_up_and_fill_in_the_nomination_form(self):
        for nominee in ["IVE - HEYA", "aespa - Supernova", "NewJeans - How Sweet"]:
            await _add("soty", nominee)

        pages = nomination_pages(get_active_hma_categories())
        page = next(p for p in pages if "soty" in p.category_ids)
        modal = NominationPageModal(2027, page, len(pages), get_user_nominations(2027, MEMBER))

        assert modal.boxes["soty"].default == "IVE - HEYA\naespa - Supernova\nNewJeans - How Sweet"

    @pytest.mark.parametrize("moment, year", [
        ("2026-12-20 17:00:00", 2027),          # December counts for the next year's awards
        ("2026-12-01 04:59:00", 2026),          # 11:59 pm on November 30 in Toronto
        ("2026-12-01 05:00:00", 2027),          # midnight on December 1 in Toronto
    ])
    async def test_the_awards_year_is_the_one_the_moment_belongs_to(self, frozen_time, moment, year):
        frozen_time(moment)

        reply = await _add("soty", "IVE - HEYA")

        assert get_user_nominations(year, MEMBER) == {"soty": ["IVE - HEYA"]}
        assert f"for the {year} HMAs" in reply.content

    async def test_the_category_can_be_typed_by_name(self):
        await _add("  song of the year ", "IVE - HEYA")

        assert get_user_nominations(2027, MEMBER) == {"soty": ["IVE - HEYA"]}

    @pytest.mark.parametrize("category", ["nope", "best_band"])
    async def test_an_unknown_or_removed_category_is_refused(self, category):
        _remove_category("best_band")

        reply = await _add(category, "IVE - HEYA")

        assert reply.content == f"❌ There's no HMA category called **{category}**. Pick one from the list as you type."
        assert reply.ephemeral
        assert not get_user_nominations(2027, MEMBER)

    async def test_a_category_removed_since_the_list_was_loaded_is_refused(self):
        load_categories()
        remove_category("best_band")

        reply = await _add("best_band", "The Rose")

        assert reply.content == "❌ **Best Band** was just removed from the HMAs, so it can't be nominated for."
        assert not get_user_nominations(2027, MEMBER)

    async def test_a_list_marker_in_front_is_dropped_like_on_the_form(self):
        await _add("soty", " 1. IVE - HEYA ")

        assert get_user_nominations(2027, MEMBER) == {"soty": ["IVE - HEYA"]}

    @pytest.mark.parametrize("typed", [" - ", " | - |  "])
    async def test_nothing_but_markers_and_separators_is_refused(self, typed):
        reply = await _add("soty", typed)

        assert reply.content == "❌ Type who or what you're nominating (separate several with `|`)."
        assert not get_user_nominations(2027, MEMBER)

    @pytest.mark.parametrize("category, name", [("best_vocal_cover", "Best Vocal Cover"),
                                                ("best_dance_cover", "Best Dance Cover")])
    async def test_a_cover_needs_a_youtube_link(self, category, name):
        refused = await _add(category, "Someone - Love Dive cover")
        saved = await _add(category, f"Someone - Love Dive cover {VIDEO}")

        assert refused.content == (f"❌ Not saved: **Someone - Love Dive cover**. **{name}** nominations need a "
                                   "YouTube link to the cover, e.g. `Artist - Song https://youtu.be/...`")
        assert saved.content.startswith("✅ Saved")
        assert get_user_nominations(2027, MEMBER) == {category: [f"Someone - Love Dive cover {VIDEO}"]}

    async def test_other_categories_need_no_link(self):
        await _add("best_ost", "IU - Love wins all")

        assert get_user_nominations(2027, MEMBER) == {"best_ost": ["IU - Love wins all"]}

    async def test_a_pick_already_saved_is_not_saved_twice(self):
        await _add("soty", "IVE - HEYA")

        reply = await _add("soty", "ive - heya")

        assert reply.content == "You'd already saved **ive - heya** in **Song of the Year**."
        assert get_user_nominations(2027, MEMBER) == {"soty": ["IVE - HEYA"]}

    async def test_a_pick_that_would_overfill_the_forms_box_is_refused(self):
        for i in range(3):
            await _add("soty", f"{i}" * 300)        # 3 x 300 characters and 2 line breaks

        reply = await _add("soty", "x" * 98)

        assert reply.content.startswith(f"❌ Not saved: **{'x' * 98}**. Your **Song of the Year** nominations would "
                                        "no longer fit that category's box on the nomination form (1000 characters)")
        assert "`/remove-hma-nomination`" in reply.content
        assert len(get_user_nominations(2027, MEMBER)["soty"]) == 3

    async def test_once_the_years_festivities_are_closed_nothing_is_saved(self):
        close_end_of_year(2027)

        reply = await _add("soty", "IVE - HEYA")

        assert reply.content.startswith("🔒 The 2027 end of year festivities are closed")
        assert not get_user_nominations(2027, MEMBER)

    def test_the_options(self):
        nomination = _option(add_hma_nomination, "nomination")
        category = _option(add_hma_nomination, "category")

        assert (nomination.min_value, nomination.max_value) == (1, 1000)       # room for several at once
        assert "Separate with |" in nomination.description
        assert "separate several with |" in add_hma_nomination.description
        assert category.autocomplete and not category.choices


class TestAddSeveralNominations:
    """/add-hma-nomination takes several nominees at once, separated by |, and says what happened to each."""

    async def test_they_are_saved_in_order_as_separate_lines_on_the_form(self):
        reply = await _add("aroty", "IVE | BABYMONSTER|  KiiiKiii ")

        assert get_user_nominations(2027, MEMBER) == {"aroty": ["IVE", "BABYMONSTER", "KiiiKiii"]}
        assert reply.content == ("✅ Saved **IVE**, **BABYMONSTER**, **KiiiKiii** in **Artist of the Year** for the "
                                 "2027 HMAs. They'll be filled in on your nomination form, and `/my-hma-nominations` "
                                 "lists everything you've saved.")

    async def test_empty_parts_markers_and_repeats_are_dropped(self):
        await _add("aroty", "IVE")

        reply = await _add("aroty", "1. aespa || - ive | AESPA | ")

        assert get_user_nominations(2027, MEMBER) == {"aroty": ["IVE", "aespa"]}
        assert reply.content.splitlines() == [
            "✅ Saved **aespa** in **Artist of the Year** for the 2027 HMAs. It'll be filled in on your nomination "
            "form, and `/my-hma-nominations` lists everything you've saved.",
            "You'd already saved **ive** in **Artist of the Year**.",
        ]

    async def test_each_nominee_is_checked_on_its_own(self):
        for i in range(3):
            await _add("best_vocal_cover", f"{VIDEO} {i}" + "x" * 250)        # nearly fills the box
        too_long = "y" * 301

        reply = await _add("best_vocal_cover", f"A {VIDEO} | No link | {too_long} | {VIDEO} {'z' * 200}")

        assert get_user_nominations(2027, MEMBER)["best_vocal_cover"][3:] == [f"A {VIDEO}"]
        assert reply.content.splitlines() == [
            f"✅ Saved **A {VIDEO}** in **Best Vocal Cover** for the 2027 HMAs. It'll be filled in on your "
            "nomination form, and `/my-hma-nominations` lists everything you've saved.",
            "❌ Not saved: **No link**. **Best Vocal Cover** nominations need a YouTube link to the cover, e.g. "
            "`Artist - Song https://youtu.be/...`",
            f"❌ Not saved, over 300 characters: **{'y' * 60}…**",
            f"❌ Not saved: **{VIDEO} {'z' * 200}**. Your **Best Vocal Cover** nominations would no longer fit that "
            "category's box on the nomination form (1000 characters). Remove one with `/remove-hma-nomination` to "
            "make room.",
        ]

    async def test_a_long_list_of_names_is_summarised_to_fit_the_reply(self):
        names = [f"Artist {i:03}" for i in range(80)]           # 80 x 10 characters

        reply = await _add("aroty", " | ".join(names))

        assert len(get_user_nominations(2027, MEMBER)["aroty"]) == 80
        assert "**Artist 023**, **Artist 024** and 55 more in **Artist of the Year**" in reply.content

    async def test_a_nominee_with_commas_gets_a_hint_about_the_separator(self):
        reply = await _add("aroty", "Ive, Babymonster, KiiiKiii")

        assert get_user_nominations(2027, MEMBER) == {"aroty": ["Ive, Babymonster, KiiiKiii"]}
        [saved, hint] = reply.content.splitlines()
        assert saved.startswith("✅ Saved **Ive, Babymonster, KiiiKiii** in **Artist of the Year**")
        assert hint == ("💡 That was saved as one nominee. To add several at once, separate them with `|`, e.g. "
                        "`IVE | BABYMONSTER | KiiiKiii` (remove this one with `/remove-hma-nomination`).")

    @pytest.mark.parametrize("category, typed", [
        ("soty", "SEVENTEEN - Love, Money, Fame | IVE - HEYA"),         # the separator was used
        ("soty", "IVE - HEYA"),                                         # no comma
        ("best_vocal_cover", f"Someone - Love, Maybe {VIDEO}"),         # a cover is one video
    ])
    async def test_no_hint_when_commas_clearly_belong_to_the_name(self, category, typed):
        reply = await _add(category, typed)

        assert reply.content.startswith("✅ Saved")
        assert "💡" not in reply.content

    async def test_no_hint_when_the_nominee_with_commas_was_already_saved(self):
        await _add("aroty", "Ive, Babymonster")

        reply = await _add("aroty", "Ive, Babymonster")

        assert reply.content == "You'd already saved **Ive, Babymonster** in **Artist of the Year**."

    async def test_when_none_can_be_checked_against_the_database_nothing_is_saved(self):
        reply = await _add("best_dance_cover", "No link | Another")

        assert not get_user_nominations(2027, MEMBER)
        assert reply.content.startswith("❌ Not saved: **No link**, **Another**.")


class TestCategorySuggestions:
    """The category is suggested by name as the member types."""

    async def test_matches_the_name_and_shows_only_the_name(self, interaction):
        assert await category_autocomplete(interaction, "song OF") == [
            app_commands.Choice(name="Song of the Year", value="soty")]

    async def test_nothing_typed_suggests_at_most_25(self, interaction):
        assert len(await category_autocomplete(interaction, "")) == 25

    async def test_removed_categories_are_not_suggested(self, interaction):
        _remove_category("soty")

        assert await category_autocomplete(interaction, "song of") == []


class TestMyNominations:
    """/my-hma-nominations lists the member's picks for this year's awards."""

    async def test_none_yet(self):
        interaction = _member()

        await my_hma_nominations.callback(interaction)

        [reply] = interaction.sent
        assert reply.ephemeral
        assert reply.content == ("You haven't saved any nominations for the 2027 HMAs yet. "
                                 "Add one with `/add-hma-nomination`.")

    async def test_lists_them_by_category_in_the_forms_order(self):
        await _add("best_ost", "IU - Love wins all")
        await _add("soty", "IVE - HEYA")
        await _add("soty", "aespa - Supernova")
        interaction = _member()

        await my_hma_nominations.callback(interaction)

        [reply] = interaction.sent
        assert reply.ephemeral and reply.kwargs["suppress_embeds"]
        assert reply.content.startswith(
            "🏆 **Your 2027 HMA nominations** (3 in 2 categories)\n\n"
            "**Song of the Year**\n• IVE - HEYA\n• aespa - Supernova\n\n"
            "**Best OST**\n• IU - Love wins all\n\n")
        assert "`/remove-hma-nomination`" in reply.content

    async def test_one_pick(self):
        await _add("soty", "IVE - HEYA")
        interaction = _member()

        await my_hma_nominations.callback(interaction)

        assert "(1 in 1 category)" in interaction.sent[0].content

    async def test_only_this_members_picks_for_this_year_in_active_categories(self, frozen_time):
        await _add("soty", "Someone else's", user_id=202)
        await _add("best_band", "The Rose")
        frozen_time("2026-11-15 16:00:00")
        await _add("soty", "Last year's")
        frozen_time("2027-03-15 16:00:00")
        _remove_category("best_band")
        interaction = _member()

        await my_hma_nominations.callback(interaction)

        assert interaction.sent[0].content.startswith("You haven't saved any nominations for the 2027 HMAs yet.")

    async def test_a_list_too_long_for_a_message_is_sent_as_a_file(self):
        for category in ["soty", "aoty", "mvoty"]:
            for i in range(3):
                await _add(category, f"{i}" * 300)
        interaction = _member()

        await my_hma_nominations.callback(interaction)

        [reply] = interaction.sent
        assert reply.via == "followup" and reply.ephemeral
        assert reply.content == "🏆 Your 2027 HMA nominations are in the file."
        interaction.response.defer.assert_awaited_once_with(ephemeral=True)
        attachment = reply.kwargs["file"]
        assert attachment.filename == "2027_my_hma_nominations.txt"
        text = attachment.fp.read().decode("utf-8")
        assert text.startswith("🏆 Your 2027 HMA nominations (9 in 3 categories)\n\nAlbum of the Year\n• 000")
        assert "**" not in text


class TestRemoveNomination:
    """/remove-hma-nomination deletes one of the member's picks, chosen from a list of them."""

    async def test_suggests_the_members_picks_by_category_and_text(self, interaction, frozen_time):
        await _add("soty", "IVE - HEYA", user_id=interaction.user.id)
        await _add("best_ost", "IU - Love wins all", user_id=interaction.user.id)
        await _add("soty", "Someone else's", user_id=202)
        frozen_time("2026-11-15 16:00:00")
        await _add("soty", "Last year's", user_id=interaction.user.id)
        frozen_time("2027-03-15 16:00:00")
        [heya, ost] = get_user_nomination_entries(2027, interaction.user.id)

        everything = await own_nomination_autocomplete(interaction, "")
        by_category = await own_nomination_autocomplete(interaction, "best o")
        by_text = await own_nomination_autocomplete(interaction, "HEYA")

        assert everything == [app_commands.Choice(name="Song of the Year: IVE - HEYA", value=str(heya.nomination_id)),
                              app_commands.Choice(name="Best OST: IU - Love wins all", value=str(ost.nomination_id))]
        assert [c.value for c in by_category] == [str(ost.nomination_id)]
        assert [c.value for c in by_text] == [str(heya.nomination_id)]

    async def test_a_long_suggestion_is_cut_to_what_discord_shows(self, interaction):
        await _add("soty", "x" * 300, user_id=interaction.user.id)

        [choice] = await own_nomination_autocomplete(interaction, "")

        assert len(choice.name) == 100

    async def test_picks_in_a_removed_category_are_not_suggested(self, interaction):
        await _add("best_band", "The Rose", user_id=interaction.user.id)
        _remove_category("best_band")

        assert await own_nomination_autocomplete(interaction, "") == []

    async def test_removes_the_chosen_pick(self):
        await _add("soty", "IVE - HEYA")
        await _add("soty", "aespa - Supernova")
        [heya, _] = get_user_nomination_entries(2027, MEMBER)
        interaction = _member()

        await remove_hma_nomination.callback(interaction, str(heya.nomination_id))

        [reply] = interaction.sent
        assert reply.ephemeral
        assert reply.content == "🗑️ Removed **IVE - HEYA** from **Song of the Year**."
        assert get_user_nominations(2027, MEMBER) == {"soty": ["aespa - Supernova"]}

    async def test_a_pick_in_a_removed_category_is_named_by_its_id(self):
        await _add("best_band", "The Rose")
        [pick] = get_user_nomination_entries(2027, MEMBER)
        _remove_category("best_band")
        interaction = _member()

        await remove_hma_nomination.callback(interaction, str(pick.nomination_id))

        assert interaction.sent[0].content == "🗑️ Removed **The Rose** from **best_band**."

    @pytest.mark.parametrize("typed", ["IVE - HEYA", "", "12345", "9" * 30])
    async def test_anything_but_one_of_their_picks_is_refused(self, typed):
        await _add("soty", "IVE - HEYA")
        interaction = _member()

        await remove_hma_nomination.callback(interaction, typed)

        assert interaction.sent[0].content == ("❌ That isn't one of your saved 2027 HMA nominations. "
                                               "Pick one from the list as you type.")
        assert get_user_nominations(2027, MEMBER) == {"soty": ["IVE - HEYA"]}

    async def test_another_members_pick_is_refused(self):
        await _add("soty", "IVE - HEYA", user_id=202)
        [theirs] = get_user_nomination_entries(2027, 202)
        interaction = _member()

        await remove_hma_nomination.callback(interaction, str(theirs.nomination_id))

        assert interaction.sent[0].content.startswith("❌ That isn't one of your saved 2027 HMA nominations.")
        assert get_user_nominations(2027, 202) == {"soty": ["IVE - HEYA"]}

    async def test_once_the_years_festivities_are_closed_nothing_is_removed(self):
        await _add("soty", "IVE - HEYA")
        [pick] = get_user_nomination_entries(2027, MEMBER)
        close_end_of_year(2027)
        interaction = _member()

        await remove_hma_nomination.callback(interaction, str(pick.nomination_id))

        assert interaction.sent[0].content.startswith("🔒 The 2027 end of year festivities are closed")
        assert get_user_nominations(2027, MEMBER) == {"soty": ["IVE - HEYA"]}

    def test_the_pick_is_chosen_from_a_list(self):
        assert _option(remove_hma_nomination, "nomination").autocomplete
