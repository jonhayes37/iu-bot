"""Tests for the host's panel in ui/trivia.py: every button, and ending the game."""

import asyncio
import io
import logging
from unittest import mock

import discord
import pytest

from config import Database
from db import trivia as db
from db.trivia import ClueStatus
from testsupport.trivia import (
    ALEX, BO, CAI, HOST, buzzed, clue_id, http_error, make_server, only_post, open_clue, opened_final, press_id,
    scores, skip_to, started_game
)
from testsupport.ui import button_labels, match_custom_id
from ui import trivia
from ui.trivia import TriviaHostButton, finish, panel_view, show_board, show_clue, show_everything, show_panel

_real_sleep = asyncio.sleep         # some tests replace it


@pytest.fixture(name="server")
def _server(databases, monkeypatch):
    databases(Database.TRIVIA, Database.MERCH)
    monkeypatch.setattr(trivia, "_post_lock", asyncio.Lock())
    monkeypatch.setattr(trivia, "_board_lock", asyncio.Lock())
    monkeypatch.setattr(trivia, "_deadlines", {})
    results = mock.AsyncMock(return_value=None)
    monkeypatch.setattr(trivia, "results_image", results)
    image = mock.AsyncMock(side_effect=lambda *_: io.BytesIO(b"PNG"))
    monkeypatch.setattr(trivia, "board_image", image)
    server = make_server()
    server.board_image = image
    server.results_image = results
    return server


@pytest.fixture(name="game_id")
def _game(server):              # pylint: disable=unused-argument
    return started_game(ALEX, BO, CAI)


def _buttons(server):
    """The host's buttons by label."""
    return {item.item.label: item for item in only_post(server.dm)["view"].children}


async def _press(server, *labels):
    """The host presses these buttons one after the other, each on the panel as it is by then."""
    for label in labels:
        await _buttons(server)[label].callback(server.interaction(HOST))


async def _settle():
    """Lets background work run until it waits for something."""
    for _ in range(30):
        await _real_sleep(0)


def _clue_post(server):
    """What the current clue's post shows."""
    return server.thread.posts[db.get_playing_game().clue_message_id]


class TestPlayingAClue:
    """The host's way through a clue."""

    async def test_starting_draws_a_picker_and_posts_the_board(self, server):
        game_id = started_game(ALEX, begin=False)
        await show_panel(server.client, game_id)

        await _press(server, "Start the game")

        assert db.get_playing_game().picker_id == ALEX
        assert only_post(server.thread)["files"]
        assert list(_buttons(server)) == [f"Category 1-{number}" for number in range(1, 7)]

    async def test_the_game_cannot_start_without_players(self, server):
        await show_panel(server.client, started_game(begin=False))

        assert _buttons(server)["Start the game"].item.disabled

    async def test_buttons_that_go_back_are_grey_and_none_ask_for_their_own_row(self, server, game_id):
        seen = {}
        await show_panel(server.client, game_id)
        for label in ("Category 1-3", "200", "Post clue"):
            seen |= _buttons(server)
            await _press(server, label)
        buzzed(db.get_playing_game().current_clue_id, ALEX, BO)
        await show_panel(server.client, game_id)
        await _press(server, "Wrong")
        seen |= _buttons(server)
        await _press(server, "Right")
        seen |= _buttons(server)

        grey = {label for label, button in seen.items() if button.item.style is discord.ButtonStyle.secondary}
        assert grey == {"Back", "Put it back", "Wrong", "Undo", "Undo the last ruling"}
        assert all(seen[label].item.style is discord.ButtonStyle.primary for label in seen.keys() - grey)
        assert all(button.item.row is None for button in seen.values())

    async def test_from_picking_to_the_next_board(self, server, game_id):
        await show_board(server.client, game_id)
        [first_board] = server.thread.posts
        await show_panel(server.client, game_id)

        await _press(server, "Category 1-3")
        assert list(_buttons(server)) == ["200", "400", "600", "800", "1000", "Back"]
        await _press(server, "600")
        assert list(server.thread.posts) == [first_board]           # only the host sees the clue
        assert list(_buttons(server)) == ["Post clue", "Put it back"]
        await _press(server, "Post clue")
        assert button_labels(_clue_post(server)["view"]) == ["BUZZ"]
        assert list(_buttons(server)) == ["Nobody got it"]

        buzzed(clue_id(game_id, 3, 600), BO, CAI)
        await show_panel(server.client, game_id)
        await _press(server, "Wrong", "Right")

        assert scores(game_id) == {ALEX: 0, BO: 0, CAI: 600}
        assert "**Answer: A1-3-600**" in _clue_post(server)["embed"].description and _clue_post(server)["view"] is None
        board = db.get_playing_game().board_message_id
        assert list(server.thread.posts)[-1] == board and first_board not in server.thread.posts
        assert "**Cai** picks" in only_post(server.dm)["embed"].description

    async def test_back_and_finished_values_and_categories(self, server, game_id, execute):
        db.close_unanswered(open_clue(game_id, 1, 200))
        execute(Database.TRIVIA, "UPDATE trivia_clues SET status = 'done' WHERE round = 1 AND category_position = 2")
        await show_panel(server.client, game_id)
        assert [label for label, button in _buttons(server).items() if button.item.disabled] == ["Category 1-2"]

        await _press(server, "Category 1-1")
        assert [label for label, button in _buttons(server).items() if button.item.disabled] == ["200"]
        await _press(server, "Back")

        assert "Category 1-1" in _buttons(server)

    async def test_wrong_reopens_the_buzzers_without_a_new_board(self, server, game_id):
        clue = open_clue(game_id)
        buzzed(clue, BO)
        await show_panel(server.client, game_id)

        await _press(server, "Wrong")

        assert button_labels(_clue_post(server)["view"]) == ["BUZZ"]
        assert list(_buttons(server)) == ["Nobody got it", "Undo"]
        server.board_image.assert_not_awaited()

    async def test_nobody_got_it_and_undo(self, server, game_id):
        open_clue(game_id)
        await show_panel(server.client, game_id)

        await _press(server, "Nobody got it")
        assert "Nobody got it." in _clue_post(server)["embed"].description
        await _press(server, "Undo the last ruling")

        assert button_labels(_clue_post(server)["view"]) == ["BUZZ"]

    async def test_someone_who_buzzed_just_before_a_restart_is_up_instead(self, server, game_id):
        clue = open_clue(game_id)
        await show_panel(server.client, game_id)
        db.buzz(clue, BO, press_id())               # the bot restarts before the buzzers lock

        await _press(server, "Nobody got it")

        assert list(_buttons(server)) == ["Right", "Wrong"] and not db.get_snapshot(game_id).ruled

    async def test_during_the_wait_for_other_buzzes_nobody_got_it_does_nothing(self, server, game_id, monkeypatch):
        clue = open_clue(game_id)
        await show_panel(server.client, game_id)
        db.buzz(clue, BO, press_id())
        monkeypatch.setattr(trivia, "_closing", {clue})

        await _press(server, "Nobody got it")

        assert db.get_snapshot(game_id).clue.status is ClueStatus.OPEN

    async def test_putting_a_daily_double_back_removes_its_post(self, server, game_id):
        await show_panel(server.client, game_id)
        await _press(server, "Category 1-2", "400")
        assert button_labels(_clue_post(server)["view"]) == ["Wager"]
        assert list(_buttons(server)) == ["Put it back"]

        await _press(server, "Put it back")

        game = db.get_playing_game()
        assert game.clue_message_id is None and list(server.thread.posts) == [game.board_message_id]

    async def test_a_daily_double_has_no_buzzer(self, server, game_id):
        clue = clue_id(game_id, 2, 400)
        db.pick_clue(clue)
        db.save_wager(clue, ALEX, 100)
        await show_panel(server.client, game_id)

        await _press(server, "Post clue")

        assert _clue_post(server).get("view") is None
        assert list(_buttons(server)) == ["Right", "Wrong"]


class TestWhenDiscordRefuses:
    """A post that fails doesn't lose the game's progress."""

    async def test_the_panel_moves_on_and_pressing_again_posts_the_clue(self, server, game_id):
        clue = clue_id(game_id, 1, 200)
        db.pick_clue(clue)
        await show_panel(server.client, game_id)
        post = _buttons(server)["Post clue"]
        working, server.thread.send.side_effect = server.thread.send.side_effect, http_error(discord.Forbidden)
        press = server.interaction(HOST)

        await post.callback(press)
        assert press.sent[0].ephemeral and trivia.REDRAW_HINT in press.sent[0].content
        assert list(_buttons(server)) == ["Nobody got it"]

        server.thread.send.side_effect = working
        await post.callback(server.interaction(HOST))
        assert button_labels(_clue_post(server)["view"]) == ["BUZZ"]

    async def test_a_game_still_closes_and_announces_hearts(self, server, game_id):
        await show_panel(server.client, game_id)
        server.thread.send.side_effect = http_error(discord.Forbidden)

        with pytest.raises(discord.Forbidden):
            await finish(server.client, game_id, award_hearts=True)

        assert only_post(server.dm)["view"] is None and len(server.news.sent) == 1

    async def test_a_late_update_does_not_reopen_the_panel_of_a_finished_game(self, server, game_id):
        await show_panel(server.client, game_id)
        await finish(server.client, game_id, award_hearts=False)

        await show_panel(server.client, game_id)

        assert only_post(server.dm)["view"] is None


class TestOldButtons:
    """Presses that no longer apply change nothing."""

    async def test_a_double_tap_rules_once(self, server, game_id):
        buzzed(open_clue(game_id), BO, CAI)
        await show_panel(server.client, game_id)
        wrong = _buttons(server)["Wrong"]

        await wrong.callback(server.interaction(HOST))
        await wrong.callback(server.interaction(HOST))

        assert [answer.user_id for answer in db.get_snapshot(game_id).waiting] == [CAI]

    async def test_an_old_category_button_just_shows_the_panel_as_it_is(self, server, game_id):
        await show_panel(server.client, game_id)
        category = _buttons(server)["Category 1-1"]
        open_clue(game_id)

        await category.callback(server.interaction(HOST))

        assert list(_buttons(server)) == ["Nobody got it"]

    async def test_only_the_host_can_use_it_and_only_until_the_game_ends(self, server, game_id):
        await show_panel(server.client, game_id)
        button = _buttons(server)["Category 1-1"]
        not_the_host, too_late = server.interaction(BO), server.interaction(HOST)

        await button.callback(not_the_host)
        db.finish_game(game_id, award_hearts=False)
        await button.callback(too_late)

        assert not_the_host.sent[0].content == too_late.sent[0].content
        assert "not hosting this game any more" in too_late.sent[0].content and too_late.sent[0].ephemeral

    async def test_the_buttons_survive_a_restart(self, interaction):
        rebuilt = await TriviaHostButton.from_custom_id(
            interaction, mock.Mock(), match_custom_id(TriviaHostButton, "trivia_host:right:3:44:101"))

        assert (rebuilt.action, rebuilt.game_id, rebuilt.target, rebuilt.user_id) == ("right", 3, 44, 101)


class TestFinal:
    """The Final from opening it to the prizes."""

    async def test_the_whole_final(self, server, game_id, execute, query):
        skip_to(execute, Database.TRIVIA, game_id, 3)
        await show_board(server.client, game_id)
        await show_panel(server.client, game_id)

        await _press(server, "Open the Final")
        [board, wagering] = server.thread.posts
        assert wagering == db.get_playing_game().clue_message_id      # the image stays above it, as it was
        assert _buttons(server)["Post clue"].item.disabled          # nobody has wagered
        clue = db.get_playing_game().current_clue_id
        for user_id, wager in ((ALEX, 100), (BO, 500), (CAI, 0)):
            db.save_wager(clue, user_id, wager)
        await show_panel(server.client, game_id)
        await _press(server, "Post clue")
        assert "⏳ Answer <t:" in _clue_post(server)["embed"].description
        assert button_labels(_clue_post(server)["view"]) == ["Answer"]

        await _press(server, "Lock answers")
        assert _clue_post(server)["view"] is None
        assert list(_buttons(server)) == ["Right", "Wrong", "Undo"]
        await _press(server, "Wrong", "Right", "Wrong")
        assert list(_buttons(server)) == ["Finish and award hearts", "Finish without hearts", "Undo the last ruling"]
        assert list(server.thread.posts) == [board, wagering] and server.board_image.await_count == 1
        await _press(server, "Finish and award hearts")

        assert "🥇 **Bo**: 500 · +15 💜" in list(server.thread.posts.values())[-1]["embed"].description
        assert only_post(server.dm)["view"] is None
        assert f"🥇 <@{BO}>: 15 hearts" in server.news.sent[0].content
        assert {row["user_id"]: row["balance"] for row in query(Database.MERCH, "SELECT * FROM users")} == {
            BO: 15, CAI: 10, ALEX: 5}

    async def test_finishing_without_hearts(self, server, game_id, execute, query):
        execute(Database.TRIVIA, "UPDATE trivia_clues SET status = 'done'")
        await show_panel(server.client, game_id)

        await _press(server, "Finish without hearts")

        assert "💜" not in only_post(server.thread)["embed"].description
        assert not server.news.sent and not query(Database.MERCH, "SELECT * FROM users")

    async def test_answers_locked_too_early_can_be_unlocked(self, server, game_id, execute):
        opened_final(execute, Database.TRIVIA, game_id, {BO: 100})
        await show_clue(server.client, game_id)
        await show_panel(server.client, game_id)

        await _press(server, "Lock answers", "Undo")

        assert db.get_snapshot(game_id).clue.status is ClueStatus.OPEN
        assert button_labels(_clue_post(server)["view"]) == ["Answer"]


class TestFinalCountdown:
    """The Final's answers lock by themselves when time is up."""

    ends: list[asyncio.Event]

    @pytest.fixture(autouse=True)
    def _waits(self, monkeypatch):
        """Each countdown ends when its event in `ends` is set."""
        monkeypatch.setattr(type(self), "ends", [], raising=False)

        async def wait(seconds):
            assert seconds == trivia.FINAL_SECONDS + trivia.LATE_ANSWER_SECONDS == 62
            self.ends.append(asyncio.Event())
            await self.ends[-1].wait()
        monkeypatch.setattr(trivia.asyncio, "sleep", wait)

    async def _time_passes(self, countdown):
        """Lets this countdown run out."""
        await _settle()
        self.ends[countdown].set()
        await _settle()

    async def _open(self, server, game_id, execute):
        opened_final(execute, Database.TRIVIA, game_id, {BO: 0, CAI: 0})
        await show_everything(server.client, game_id)
        await _settle()

    async def test_when_time_is_up_the_host_judges(self, server, game_id, execute):
        await self._open(server, game_id, execute)
        assert "⏳ Answer <t:" in _clue_post(server)["embed"].description

        await self._time_passes(0)

        assert "⏳ Time is up!" in _clue_post(server)["embed"].description and _clue_post(server)["view"] is None
        assert list(_buttons(server)) == ["Right", "Wrong", "Undo"]

    async def test_redrawing_does_not_give_more_time(self, server, game_id, execute):
        await self._open(server, game_id, execute)

        await show_everything(server.client, game_id)
        await _settle()

        assert len(self.ends) == 1

    async def test_undo_gives_a_new_countdown_that_the_old_one_does_not_end(self, server, game_id, execute):
        await self._open(server, game_id, execute)
        await _press(server, "Lock answers", "Undo")
        await _settle()

        await self._time_passes(0)
        assert db.get_snapshot(game_id).clue.status is ClueStatus.OPEN

        await self._time_passes(1)
        assert db.get_snapshot(game_id).clue.status is ClueStatus.JUDGING

    async def test_nothing_happens_if_the_game_ended_meanwhile(self, server, game_id, execute):
        await self._open(server, game_id, execute)
        await finish(server.client, game_id, award_hearts=False)
        posts = len(server.thread.posts)

        await self._time_passes(0)

        assert len(server.thread.posts) == posts


class TestFinish:
    """Ending a game when something is missing."""

    async def test_the_results_are_an_image_with_everyones_picture(self, server, game_id):
        server.results_image.return_value = io.BytesIO(b"PNG")

        await finish(server.client, game_id, award_hearts=True)

        post = only_post(server.thread)
        assert post["file"].filename == "results.png" and "embed" not in post
        title, standings, hearts_awarded, pictures = server.results_image.call_args.args
        assert (title, len(standings), hearts_awarded) == ("Night 5", 3, True)
        assert set(pictures) == {ALEX, BO, CAI}

    async def test_a_game_ends_once(self, server, game_id):
        assert await finish(server.client, game_id, award_hearts=True)
        assert not await finish(server.client, game_id, award_hearts=True)

        assert len(server.thread.posts) == 1 and len(server.news.sent) == 1

    async def test_a_game_without_players_announces_no_hearts(self, server):
        await finish(server.client, started_game(begin=False), award_hearts=True)

        assert "Nobody played." in only_post(server.thread)["embed"].description and not server.news.sent

    @pytest.mark.parametrize("missing", [True, False], ids=["no channel", "refused"])
    async def test_a_failed_announcement_is_logged(self, server, game_id, caplog, missing):
        if missing:
            server.guild.text_channels.clear()
        else:
            server.news.send.side_effect = http_error(discord.Forbidden)

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            assert await finish(server.client, game_id, award_hearts=True)

        assert "announce the hearts" in caplog.text

    async def test_a_panel_that_is_gone_is_logged(self, server, game_id, caplog):
        db.set_panel_message(game_id, 12345)
        server.client.get_user.side_effect = lambda _: None

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            assert await finish(server.client, game_id, award_hearts=False)

        assert "could not close the host's panel" in caplog.text


async def test_every_panel_fits_in_discords_limits(game_id, execute):
    execute(Database.TRIVIA, "UPDATE trivia_clues SET category = ?", "c" * 40)
    snapshot = db.get_snapshot(game_id)

    for view in (panel_view(snapshot), panel_view(snapshot, 1)):
        rows = view.to_components()
        ids = [button["custom_id"] for row in rows for button in row["components"]]
        assert len(rows) <= 5 and len(ids) == len(set(ids)) and all(len(custom_id) <= 100 for custom_id in ids)
