"""Tests for commands/top_100.py: uploading a year's final Top 100 and looking back at them."""

from unittest import mock

import discord
import pytest

from commands.top_100 import (
    MAX_FILE_SIZE, artist_autocomplete, top_100, top_100_artist, top_100_artist_points, top_100_artists,
    top_100_number_ones, top_100_set, year_autocomplete
)
from config import Database
from db.top_songs import get_top_100_songs, save_top_100
from services.top_100 import read_ranking


@pytest.fixture(autouse=True)
def _databases(databases, frozen_time):
    frozen_time("2026-12-21 17:00:00")
    databases(Database.HMAS, Database.TOP_SONGS)


def _ranking(songs=100, artist="Act{}", points=" | 5"):
    return "\n".join(f"{place}. {artist.format(place)} // Song{points}" for place in range(1, songs + 1))


@pytest.fixture(name="rankings")
def _rankings():
    """A full Top 100 with points for 2026, and two songs without them for 2025."""
    for year, text in ((2025, "1. IVE // XOXZ\n2. Gaeul (IVE) // Odd"), (2026, _ranking())):
        save_top_100(year, read_ranking(year, text).songs)


def _upload(content, size=None):
    content = content if isinstance(content, bytes) else content.encode()
    file = mock.MagicMock(spec=discord.Attachment, size=len(content) if size is None else size)
    file.read = mock.AsyncMock(return_value=content)
    return file


@pytest.mark.usefixtures("rankings")
class TestLookingBack:
    """The public commands."""

    @pytest.mark.parametrize("command, options, title, first, lines", [
        (top_100, (2026,), "Top 25 songs of 2026", "**1.** [5 pts] Act1 - Song", 25),
        (top_100, (2026, "76-100"), "Top songs of 2026: 76 to 100", "**76.** [5 pts] Act76 - Song", 25),
        (top_100, (2026, "All"), "Top 100 songs of 2026", "**1.** [5 pts] Act1 - Song", 100),
        (top_100, (2025,), "Top 25 songs of 2025", "**1.** IVE - XOXZ", 2),
        (top_100_artist, ("ive",), "IVE in the Top 100", "🎵 **2 songs** in the Top 100", 6),
        (top_100_artists, (), "Most Top 100 songs of all time", "**1.** [2 songs] IVE (highest #1)", 27),
        (top_100_artists, (2025,), "Most Top 100 songs in 2025", "**1.** [2 songs] IVE (highest #1)", 2),
        (top_100_number_ones, (), "Number ones", "**2026**: [5 pts] Act1 - Song", 2),
        (top_100_artist_points, (), "Most Top 100 points of all time", "**1.** [199 pts] IVE (2 songs)", 25),
    ])
    async def test_the_results_are_posted_for_everyone(self, interaction, command, options, title, first, lines):
        await command.callback(interaction, *options)

        [reply] = interaction.sent
        assert not reply.ephemeral
        assert reply.embed.title == title
        shown = reply.embed.description.split("\n")
        assert (shown[0], len(shown)) == (first, lines)

    async def test_how_the_points_leaderboard_counts_is_explained(self, interaction):
        await top_100_artist_points.callback(interaction)

        assert interaction.sent[0].embed.footer.text.startswith("Every year, a song scores 100 points at #1")

    async def test_points_are_only_explained_when_there_are_some(self, interaction):
        await top_100.callback(interaction, 2026)
        await top_100.callback(interaction, 2025)

        with_points, without = (reply.embed for reply in interaction.sent)
        assert with_points.footer.text.startswith("Songs level on points were put in order")
        assert "footer" not in without.to_dict()

    async def test_a_ranking_too_long_for_an_embed_is_sent_as_a_file(self, interaction):
        save_top_100(2024, read_ranking(2024, _ranking(artist="A very long name for an artist number {}")).songs)

        await top_100.callback(interaction, 2024, "All")

        [reply] = interaction.sent
        text = reply.kwargs["file"].fp.read().decode()
        assert "**100.** [5 pts] A very long name for an artist number 100 - Song" in text
        assert text.endswith("a random draw.")

    @pytest.mark.parametrize("command, options, text", [
        (top_100, (2019,), "❌ There is no Top 100 for 2019. There is for: 2026, 2025."),
        (top_100, (2025, "26-50"), "❌ The 2025 ranking doesn't go down to place 26."),
        (top_100_artist, ("nobody",), "❌ **nobody** hasn't had a song in a Top 100."),
        (top_100_artists, (2019,), "❌ There is no Top 100 for 2019."),
    ])
    async def test_what_does_not_exist_is_explained_privately(self, interaction, command, options, text):
        await command.callback(interaction, *options)

        [reply] = interaction.sent
        assert reply.ephemeral
        assert reply.content.startswith(text)

    async def test_years_and_artists_are_suggested(self, interaction):
        assert [choice.value for choice in await year_autocomplete(interaction, "")] == [2026, 2025]
        assert [choice.value for choice in await year_autocomplete(interaction, "25")] == [2025]
        assert [choice.value for choice in await artist_autocomplete(interaction, "")][:2] == ["IVE", "Act1"]


@pytest.mark.parametrize("command, options", [
    (top_100, (2026,)), (top_100_artist, ("IVE",)), (top_100_artists, ()), (top_100_number_ones, ()),
    (top_100_artist_points, ())])
async def test_nothing_shows_before_a_ranking_is_uploaded(interaction, command, options):
    await command.callback(interaction, *options)

    [reply] = interaction.sent
    assert reply.ephemeral
    assert reply.content == "❌ There are no Top 100 rankings yet."


class TestUploading:
    """/top-100-set"""

    async def test_the_ranking_is_saved_and_the_admin_sees_how_it_was_read(self, admin_interaction):
        file = _upload("\ufeff1. Dayoung (WJSN) // Body | 40\n2. XG // Gala")

        await top_100_set.callback(admin_interaction, 2026, file)

        [reply] = admin_interaction.sent
        assert reply.content.startswith("✅ **Saved the 2026 Top 100** (2 songs). Everyone can see it")
        assert "🆕 New artist and group: Dayoung → WJSN" in reply.content
        assert reply.kwargs["file"].fp.read().decode() == (
            "1. Dayoung (WJSN) // Body → Dayoung (related: WJSN)\n2. XG // Gala → XG")
        assert [(song.artist, song.points) for song in get_top_100_songs()] == [("Dayoung (WJSN)", 40), ("XG", None)]

    async def test_uploading_again_replaces_it(self, admin_interaction):
        await top_100_set.callback(admin_interaction, 2026, _upload("1. IVE // Odd"))
        await top_100_set.callback(admin_interaction, 2026, _upload("1. XG // Gala"))

        assert "instead of the one saved before" in admin_interaction.sent[1].content
        assert [song.artist for song in get_top_100_songs()] == ["XG"]

    async def test_notes_too_long_for_a_message_go_in_the_file(self, admin_interaction):
        await top_100_set.callback(admin_interaction, 2026, _upload(_ranking(artist="An artist called number {}")))

        [reply] = admin_interaction.sent
        assert reply.content.endswith("Start with the notes at the top.")
        assert reply.kwargs["file"].fp.read().decode().startswith("🆕 New artist: An artist called number 1, ")

    @pytest.mark.parametrize("year, file, text", [
        (2019, _upload("1. IVE // Odd"), "❌ The year has to be from 2020 to 2026."),
        (2027, _upload("1. IVE // Odd"), "❌ The year has to be from 2020 to 2026."),
        (2026, _upload("1. IVE // Odd", size=MAX_FILE_SIZE + 1), "❌ That file is too big to be a Top 100."),
        (2026, _upload(b"\xff\xfe\x00"), "❌ That isn't a text file."),
        (2026, _upload("IVE"), "❌ Nothing was saved. Fix these and upload it again:\n• Not like"),
    ])
    async def test_a_bad_upload_changes_nothing(self, admin_interaction, year, file, text):
        await top_100_set.callback(admin_interaction, year, file)

        [reply] = admin_interaction.sent
        assert reply.content.startswith(text)
        assert not get_top_100_songs()

    async def test_only_the_first_problems_are_listed(self, admin_interaction):
        await top_100_set.callback(admin_interaction, 2026, _upload("\n".join(["x" * 500] * 12)))

        [reply] = admin_interaction.sent
        assert reply.content.endswith("…and 2 more.")
        assert len(reply.content) < 2000
