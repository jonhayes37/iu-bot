"""Tests for commands/hma_history.py: the public commands that look back at past HMAs."""

from types import SimpleNamespace

import pytest

from commands.hma_history import (
    artist_autocomplete, award_autocomplete, hma_artist, hma_artist_year, hma_award_history,
    hma_results, hma_winners, year_autocomplete
)
from config import Database
from db.hmas import Win, save_hma_vote, save_hma_winners, set_final_nominees
from ui.results import MAX_EMBED_LENGTH
from utils.nominees import NomineeArtists

IVE, XG = NomineeArtists(("IVE",)), NomineeArtists(("XG",))


@pytest.fixture(autouse=True)
def _databases(databases):
    databases(Database.HMAS)


@pytest.fixture(name="results")
def _results():
    """IVE won Song of the Year in 2025 and Artist of the Year in 2026. XG was a finalist both times."""
    for year, category_id, nominees in ((2025, "soty", ("IVE - A", "XG - B")), (2026, "aroty", ("IVE", "XG"))):
        set_final_nominees(year, category_id, list(nominees), dict(zip(nominees, (IVE, XG))))
        save_hma_vote(year, 1, category_id, *nominees, None)
        save_hma_winners(year, [Win(category_id, nominees[0])])


@pytest.mark.usefixtures("results")
@pytest.mark.parametrize("command, options, title, text", [
    (hma_results, ("soty", 2025), "2025 Song of the Year", "`[3 pts]` 🏆 **IVE - A**\n`[2 pts]` XG - B"),
    (hma_results, ("Song of the Year", 2025), "2025 Song of the Year", "`[3 pts]` 🏆 **IVE - A**"),
    (hma_winners, (2025,), "2025 HallyU Music Awards winners", "__**Daesang**__\n**Song of the Year**: IVE - A"),
    (hma_winners, (2026,), "2026 HallyU Music Awards winners", "__**Daesang**__\n**Artist of the Year**: IVE"),
    (hma_award_history, ("soty",), "Song of the Year winners", "**2025**: IVE - A"),
    (hma_artist, ("ive",), "IVE at the HMAs", "🏆 **2 wins**: 2 Daesang"),
    (hma_artist, ("XG",), "XG at the HMAs", "No wins yet."),
    (hma_artist_year, ("IVE", 2025), "IVE at the 2025 HMAs", "**Song of the Year**: A"),
    (hma_artist_year, ("IVE", 2026), "IVE at the 2026 HMAs", "**Artist of the Year**"),
    (hma_artist_year, ("XG", 2025), "XG at the 2025 HMAs", "No wins this year."),
])
async def test_the_results_are_posted_for_everyone(interaction, command, options, title, text):
    await command.callback(interaction, *options)

    [reply] = interaction.sent
    assert not reply.ephemeral
    assert reply.embed.title == title
    assert reply.embed.description.startswith(text)


@pytest.mark.usefixtures("results")
@pytest.mark.parametrize("command, options, text", [
    (hma_results, ("nope", 2025), "❌ There are no results for an award called **nope**."),
    (hma_results, ("soty", 2026), "❌ There are no Song of the Year results for 2026. There are for: 2025."),
    (hma_winners, (2019,), "❌ There are no HMA results for 2019. There are for: 2026, 2025."),
    (hma_award_history, ("nope",), "❌ There are no results for an award called **nope**."),
    (hma_artist, ("nope",), "❌ I can't find **nope** in the HMAs."),
    (hma_artist_year, ("nope", 2025), "❌ I can't find **nope** in the HMAs."),
    (hma_artist_year, ("IVE", 2019), "❌ There are no HMA results for 2019."),
])
async def test_what_does_not_exist_is_explained_privately(interaction, command, options, text):
    await command.callback(interaction, *options)

    [reply] = interaction.sent
    assert reply.ephemeral
    assert reply.content.startswith(text)


async def test_nothing_shows_before_the_winners_are_recorded(interaction):
    set_final_nominees(2026, "soty", ["IVE - A", "XG - B"], {"IVE - A": IVE})
    save_hma_vote(2026, 1, "soty", "IVE - A", "XG - B", None)
    interaction.namespace = SimpleNamespace(award="soty")

    await hma_winners.callback(interaction, 2026)
    await hma_results.callback(interaction, "soty", 2026)

    assert [reply.ephemeral for reply in interaction.sent] == [True, True]
    assert interaction.sent[0].content == "❌ There are no HMA results yet."
    assert not await award_autocomplete(interaction, "")
    assert not await artist_autocomplete(interaction, "")
    assert not await year_autocomplete(interaction, "")


async def test_results_too_long_for_an_embed_are_sent_as_a_file(interaction):
    name = "x" * 100
    nominees = [f"{name}{i}" for i in range(MAX_EMBED_LENGTH // 100)]
    set_final_nominees(2026, "soty", nominees)
    save_hma_winners(2026, [Win("soty", nominees[0])])

    await hma_results.callback(interaction, "soty", 2026)

    interaction.response.defer.assert_awaited_once_with()
    [reply] = interaction.sent
    assert reply.content == "**2026 Song of the Year** is in the file."
    assert name in reply.kwargs["file"].fp.read().decode()


@pytest.mark.usefixtures("results")
class TestSuggestions:
    """What is suggested as people type."""

    async def test_awards_and_artists_with_results(self, interaction):
        assert [(c.name, c.value) for c in await award_autocomplete(interaction, "song")] == [
            ("Song of the Year", "soty")]
        assert [c.value for c in await artist_autocomplete(interaction, "")] == ["IVE"]

    @pytest.mark.parametrize("options, typed, years", [
        ({}, "", [2026, 2025]),
        ({}, "25", [2025]),
        ({"award": "soty"}, "", [2025]),            # only the years it was given
        ({"award": "so"}, "", [2026, 2025]),        # still being typed
    ])
    async def test_years(self, interaction, options, typed, years):
        interaction.namespace = SimpleNamespace(**options)

        assert [c.value for c in await year_autocomplete(interaction, typed)] == years

    def test_every_option_is_required_and_suggested_as_you_type(self):
        for command in (hma_results, hma_winners, hma_award_history, hma_artist, hma_artist_year):
            assert all(option.autocomplete for option in command.parameters), command.name
            assert all(option.required for option in command.parameters)
