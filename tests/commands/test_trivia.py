"""Tests for commands/trivia.py: loading, starting and ending a trivia game."""

import asyncio
import io
from unittest import mock

import discord
import pytest

from commands import trivia as commands
from commands.trivia import (
    trivia_adjust_score, trivia_end, trivia_panel, trivia_skip_ahead, trivia_start, trivia_upload
)
from config import Database
from db import trivia as db
from db.trivia import GameStatus
from testsupport.trivia import (
    ALEX, BO, CAI, HOST, game_text, http_error, make_server, only_post, open_clue, scores, started_game
)
from testsupport.ui import button_labels
from ui import trivia as ui
from utils.trivia import read_game_file


@pytest.fixture(name="server")
def _server(databases, monkeypatch):
    databases(Database.TRIVIA, Database.MERCH)
    monkeypatch.setattr(ui, "_post_lock", asyncio.Lock())
    monkeypatch.setattr(ui, "_board_lock", asyncio.Lock())
    monkeypatch.setattr(ui, "_deadlines", {})
    monkeypatch.setattr(ui, "results_image", mock.AsyncMock(return_value=None))
    monkeypatch.setattr(ui, "board_image", mock.AsyncMock(side_effect=lambda *_: io.BytesIO(b"PNG")))
    monkeypatch.setattr(commands, "preview_image", mock.AsyncMock(side_effect=lambda *_: io.BytesIO(b"PNG")))
    return make_server()


def _file(text, size=1000):
    attachment = mock.Mock(spec=discord.Attachment, size=size)
    attachment.read = mock.AsyncMock(return_value=text if isinstance(text, bytes) else text.encode("utf-8"))
    return attachment


async def _upload(server, text, **kwargs):
    interaction = server.interaction()
    await trivia_upload.callback(interaction, _file(text, **kwargs))
    return interaction.sent[0]


def _ready_game(title="Night 5"):
    db.save_game(read_game_file(game_text(title)))
    return next(game.game_id for game in db.get_games(GameStatus.READY) if game.title == title)


class TestUpload:
    """/trivia-upload."""

    async def test_a_good_file_is_saved_with_a_private_preview(self, server):
        interaction = server.interaction()

        await trivia_upload.callback(interaction, _file("\ufeff" + game_text()))

        interaction.response.defer.assert_awaited_once_with(ephemeral=True)
        [reply] = interaction.sent
        assert "✅ **Night 5** is loaded: 61 clues, 0 with a media note." in reply.content
        assert "Category 1-2 for 400 (round 1), Category 2-1 for 800 (round 2)" in reply.content
        assert "Final: The Final category" in reply.content
        assert [file.filename for file in reply.kwargs["files"]] == ["round_1.png", "round_2.png"]
        assert [game.title for game in db.get_games(GameStatus.READY)] == ["Night 5"]

    async def test_replacing_a_game_is_mentioned(self, server):
        await _upload(server, game_text())

        assert "instead of the one uploaded before" in (await _upload(server, game_text())).content

    async def test_a_game_without_its_daily_doubles_is_not_saved(self, server):
        reply = await _upload(server, game_text(doubles=()))

        assert "Nothing was saved" in reply.content and "• Round 1 needs 1 Daily Double, but has 0." in reply.content
        assert not db.get_games(GameStatus.READY)

    async def test_the_upload_works_when_the_preview_cannot_be_drawn(self, server):
        commands.preview_image.side_effect = lambda *_: None

        assert not (await _upload(server, game_text())).kwargs["files"]
        assert db.get_games(GameStatus.READY)

    async def test_problems_are_listed_and_nothing_is_saved(self, server):
        few = await _upload(server, game_text().replace("title: Night 5", "title:"))
        many = await _upload(server, "title: x\n== Round 1\n" + "oops\n" * 20)

        assert "Nothing was saved" in few.content and "• Line 1: the title is empty" in few.content
        assert "more." not in few.content and "…and " in many.content and len(many.content) < 2000
        assert not db.get_games(GameStatus.READY)

    async def test_files_that_are_not_games_are_refused(self, server):
        assert "too big" in (await _upload(server, "x", size=10**6)).content
        assert "isn't a text file" in (await _upload(server, b"\xff\xfe\x00PNG")).content

    async def test_a_game_that_was_started_cannot_be_replaced(self, server):
        started_game(ALEX)

        assert "already been started" in (await _upload(server, game_text())).content


class TestStart:
    """/trivia-start."""

    async def test_it_opens_the_game_in_this_thread_and_dms_the_panel(self, server):
        game_id = _ready_game()
        interaction = server.interaction()

        await trivia_start.callback(interaction, game_id)

        assert button_labels(only_post(server.thread)["view"]) == ["Join"]
        assert button_labels(only_post(server.dm)["view"]) == ["Start the game"]
        assert interaction.sent[0].ephemeral and "in your DMs" in interaction.sent[0].content
        game = db.get_playing_game()
        assert (game.game_id, game.host_id, game.thread_id) == (game_id, HOST, server.thread.id)

    async def test_closed_dms_are_explained_and_the_game_stays_open(self, server):
        server.dm.send.side_effect = http_error(discord.Forbidden)
        interaction = server.interaction()

        await trivia_start.callback(interaction, _ready_game())

        assert interaction.sent[0].content == commands.DMS_CLOSED
        assert db.get_playing_game()

    async def test_a_post_that_fails_leaves_the_game_ready(self, server):
        server.thread.send.side_effect = http_error(discord.Forbidden)

        with pytest.raises(discord.Forbidden):
            await trivia_start.callback(server.interaction(), _ready_game())

        assert db.get_playing_game() is None and len(db.get_games(GameStatus.READY)) == 1

    async def test_what_cannot_be_started(self, server):
        unknown, second = server.interaction(), server.interaction()
        await trivia_start.callback(unknown, 99)
        started_game(ALEX)
        await trivia_start.callback(second, _ready_game("Another"))

        assert "Pick one of the suggested games" in unknown.sent[0].content
        assert "**Night 5** is still being played" in second.sent[0].content

    async def test_only_games_that_are_ready_are_suggested(self, server, interaction):
        started_game(ALEX)
        _ready_game("Practice")
        _ready_game("Night 6")
        suggest = getattr(commands, "_ready_autocomplete")

        assert [choice.name for choice in await suggest(interaction, "")] == ["Night 6", "Practice"]
        assert [choice.name for choice in await suggest(interaction, "prac")] == ["Practice"]
        assert server.thread.posts == {}


class TestDuringAGame:
    """/trivia-panel, /trivia-adjust-score, /trivia-skip-ahead and /trivia-end."""

    @pytest.mark.parametrize("command, options", [
        (trivia_panel, ()), (trivia_adjust_score, (mock.Mock(), 5)), (trivia_skip_ahead, (0,)),
        (trivia_end, (True,))])
    async def test_they_need_a_game(self, server, command, options):
        interaction = server.interaction()

        await command.callback(interaction, *options)

        assert (interaction.sent[0].content, interaction.sent[0].ephemeral) == (f"❌ {commands.NO_GAME}", True)

    async def test_whoever_asks_for_the_panel_becomes_the_host(self, server):
        started_game(ALEX)
        db.set_host(db.get_playing_game().game_id, 999)
        interaction = server.interaction(HOST)

        await trivia_panel.callback(interaction)

        assert db.get_playing_game().host_id == HOST
        assert server.dm.posts and "new host panel" in interaction.sent[0].content

    async def test_adjusting_a_score_updates_the_board_and_the_panel(self, server):
        game_id = started_game(ALEX, BO)
        interaction = server.interaction()

        await trivia_adjust_score.callback(interaction, server.members[BO], -200)

        assert scores(game_id)[BO] == -200
        assert interaction.sent[0].content == "✅ Bo now has **-200** (-200)."
        assert only_post(server.thread)["files"] and "-200 - Bo" in only_post(server.dm)["embed"].description

    async def test_adjusting_before_the_board_begins_posts_no_board(self, server):
        started_game(ALEX, begin=False)

        await trivia_adjust_score.callback(server.interaction(), server.members[ALEX], 100)

        assert not server.thread.posts

    async def test_only_players_can_be_adjusted(self, server):
        started_game(ALEX)
        interaction = server.interaction()

        await trivia_adjust_score.callback(interaction, server.members[CAI], 100)

        assert interaction.sent[0].content == "❌ Cai isn't playing."

    async def test_skipping_ahead_draws_the_next_board(self, server):
        started_game(ALEX)
        interaction = server.interaction()

        await trivia_skip_ahead.callback(interaction, 0)

        assert (interaction.sent[0].content, interaction.sent[0].ephemeral) == ("✅ Skipped 30 clues.", True)
        assert only_post(server.thread)["files"]
        assert button_labels(only_post(server.dm)["view"])[0] == "Category 2-1"

    async def test_skipping_leaves_the_clues_asked_for(self, server):
        started_game(ALEX)
        await trivia_skip_ahead.callback(server.interaction(), 2)
        one, none = server.interaction(), server.interaction()

        await trivia_skip_ahead.callback(one, 1)
        await trivia_skip_ahead.callback(none, 1)

        assert one.sent[0].content == "✅ Skipped 1 clue."
        assert none.sent[0].content == "❌ There is nothing to skip: 1 or fewer clues are left on this board."

    async def test_clues_cannot_be_skipped_during_a_clue(self, server):
        open_clue(started_game(ALEX))
        interaction = server.interaction()

        await trivia_skip_ahead.callback(interaction, 0)

        assert "between clues" in interaction.sent[0].content and not server.thread.posts

    async def test_ending_early_posts_the_standings(self, server):
        started_game(ALEX)
        interaction = server.interaction()

        await trivia_end.callback(interaction, True)

        assert db.get_playing_game() is None
        assert "🥇 **Alex**: 0 · +15 💜" in only_post(server.thread)["embed"].description
        assert interaction.sent[0].content == "✅ **Night 5** is over."
