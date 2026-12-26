"""Tests for ui/trivia.py: the players' buttons and forms, and the posts they change."""

import asyncio
import io
import logging
from unittest import mock

import discord
import pytest

from config import Database
from db import trivia as db
from db.trivia import ClueStatus, Ruling
from testsupport.trivia import (
    ALEX, BO, CAI, HOST, buzzed, clue_id, http_error, make_server, only_post, open_clue, opened_final, press_id,
    rule_all, skip_to, started_game
)
from testsupport.ui import button_labels, fill, match_custom_id
from ui import trivia
from ui.trivia import (
    TriviaAnswerButton, TriviaBuzzButton, TriviaJoinButton, TriviaWagerButton, lobby_view, show_board, show_clue,
    show_everything, show_panel
)


@pytest.fixture(name="server")
def _server(databases, monkeypatch):
    """A server with a trivia database, boards that render, and buzzers that lock without a wait."""
    databases(Database.TRIVIA, Database.MERCH)
    monkeypatch.setattr(trivia, "BUZZ_WINDOW_SECONDS", 0)
    monkeypatch.setattr(trivia, "_post_lock", asyncio.Lock())
    monkeypatch.setattr(trivia, "_board_lock", asyncio.Lock())
    monkeypatch.setattr(trivia, "_deadlines", {})
    monkeypatch.setattr(trivia, "results_image", mock.AsyncMock(return_value=None))
    image = mock.AsyncMock(side_effect=lambda *_: io.BytesIO(b"PNG"))
    monkeypatch.setattr(trivia, "board_image", image)
    server = make_server()
    server.board_image = image
    return server


@pytest.fixture(name="game_id")
def _game(server):              # pylint: disable=unused-argument
    return started_game(ALEX, BO, CAI)


async def _drawn():
    """Waits for the buzzers to lock and the posts to be drawn."""
    while trivia._tasks:        # pylint: disable=protected-access
        await asyncio.gather(*trivia._tasks)        # pylint: disable=protected-access


class TestJoining:
    """The Join button."""

    async def test_joining_updates_the_post_and_the_hosts_panel(self, server):
        game_id = started_game(begin=False)
        press = server.interaction(ALEX)

        await TriviaJoinButton(game_id).callback(press)

        assert "**Players:** Alex" in press.sent[0].text
        assert (press.sent[1].content, press.sent[1].ephemeral) == ("✅ You're in! Good luck.", True)
        assert "**Joined (1):** Alex" in only_post(server.dm)["embed"].description
        assert not server.thread.posts          # the board waits until the host starts it

    async def test_joining_again_changes_nothing(self, server, game_id):
        press = server.interaction(ALEX)

        await TriviaJoinButton(game_id).callback(press)

        assert (press.sent[0].content, press.sent[0].ephemeral) == ("You're already in this game.", True)

    async def test_a_latecomer_appears_on_the_board(self, server):
        game_id = started_game(ALEX)
        await show_board(server.client, game_id)

        await TriviaJoinButton(game_id).callback(server.interaction(BO))

        assert server.board_image.await_count == 2 and len(server.thread.posts) == 1

    async def test_a_player_is_not_bothered_when_the_host_cannot_be_dmed(self, server, caplog):
        game_id = started_game(begin=False)
        server.dm.send.side_effect = http_error(discord.Forbidden)
        press = server.interaction(ALEX)

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            await TriviaJoinButton(game_id).callback(press)

        assert [sent.content for sent in press.sent][1:] == ["✅ You're in! Good luck."]
        assert "could not update the host's panel" in caplog.text

    async def test_the_button_survives_a_restart(self, interaction):
        assert button_labels(lobby_view(7)) == ["Join"]
        rebuilt = await TriviaJoinButton.from_custom_id(
            interaction, mock.Mock(), match_custom_id(TriviaJoinButton, "trivia_join:7"))

        assert rebuilt.game_id == 7


class TestBuzzing:
    """The buzzer."""

    async def test_the_fastest_press_is_up_even_if_it_arrives_last(self, server, game_id):
        clue = open_clue(game_id)
        await show_clue(server.client, game_id)
        late, early = server.interaction(BO, press_id(250)), server.interaction(CAI, press_id(0))

        await TriviaBuzzButton(clue).callback(late)
        await TriviaBuzzButton(clue).callback(early)
        await _drawn()

        post = only_post(server.thread)
        assert "🎤 **Cai** is up!\nNext: Bo (+0.25s)" in post["embed"].description
        assert button_labels(post["view"]) == ["Locked"]
        assert button_labels(only_post(server.dm)["view"]) == ["Right", "Wrong"]
        assert not late.sent and late.response.defer.await_count == 1

    async def test_a_press_that_does_not_count_says_why(self, server, game_id):
        clue = open_clue(game_id)
        buzzed(clue, BO)
        replies = []
        for user_id in (CAI, HOST):
            press = server.interaction(user_id)
            await TriviaBuzzButton(clue).callback(press)
            replies.append((press.sent[0].content, press.sent[0].ephemeral))

        assert replies == [("🔒 The buzzers are locked.", True),
                           ("You're not in this game. Press **Join** on the game's first post to play.", True)]

    async def test_reopened_buzzers_lock_again_for_the_next_player(self, server, game_id):
        clue = open_clue(game_id)
        await TriviaBuzzButton(clue).callback(server.interaction(BO))
        await _drawn()
        rule_all(game_id, Ruling.WRONG)

        await TriviaBuzzButton(clue).callback(server.interaction(CAI))
        await _drawn()

        assert db.get_snapshot(game_id).clue.status is ClueStatus.JUDGING

    async def test_a_failure_to_show_the_queue_is_logged_and_the_buzz_is_kept(self, server, game_id, caplog):
        clue = open_clue(game_id)
        server.thread.send.side_effect = http_error(discord.Forbidden)

        await TriviaBuzzButton(clue).callback(server.interaction(BO))
        await _drawn()

        assert "could not show who is up" in caplog.text
        assert db.get_snapshot(game_id).waiting[0].user_id == BO

    async def test_a_game_ended_during_the_wait_draws_nothing(self, server, game_id):
        clue = open_clue(game_id)
        await TriviaBuzzButton(clue).callback(server.interaction(BO))
        db.finish_game(game_id, award_hearts=False)

        await _drawn()

        assert not server.thread.posts and not server.dm.posts

    async def test_the_button_survives_a_restart(self, interaction):
        rebuilt = await TriviaBuzzButton.from_custom_id(
            interaction, mock.Mock(), match_custom_id(TriviaBuzzButton, "trivia_buzz:31"))

        assert (rebuilt.clue_id, rebuilt.item.label, rebuilt.item.disabled) == (31, "BUZZ", False)


class TestWagers:
    """The wager button and its form."""

    @staticmethod
    async def _form(server, clue, user_id):
        press = server.interaction(user_id)
        await TriviaWagerButton(clue).callback(press)
        return press.response.send_modal.call_args.args[0]

    @staticmethod
    async def _submit(server, form, user_id, amount):
        fill(form.amount, amount)
        press = server.interaction(user_id)
        await form.on_submit(press)
        return press.sent[0]

    async def test_a_daily_double_moves_on_once_its_picker_wagers(self, server, game_id):
        clue = clue_id(game_id, 2, 400)
        db.pick_clue(clue)
        await show_clue(server.client, game_id)
        assert button_labels(only_post(server.thread)["view"]) == ["Wager"]

        reply = await self._submit(server, await self._form(server, clue, ALEX), ALEX, " 1,000 ")

        assert (reply.content, reply.ephemeral) == ("✅ You wagered **1000**.", True)
        post = only_post(server.thread)
        assert "**Alex** wagers **1000**" in post["embed"].description and post["view"] is None
        assert button_labels(only_post(server.dm)["view"]) == ["Post clue", "Put it back"]

    @pytest.mark.parametrize("typed", ["1001", "-5", "lots", "1.5", "²"])
    async def test_a_wager_outside_the_limit_is_refused(self, server, game_id, typed):
        clue = clue_id(game_id, 2, 400)
        db.pick_clue(clue)

        reply = await self._submit(server, await self._form(server, clue, ALEX), ALEX, typed)

        assert "You must wager between 0 and 1000!" in reply.content and reply.ephemeral
        assert not db.get_snapshot(game_id).answers

    async def test_someone_with_points_wagers_at_least_one(self, server, game_id):
        db.adjust_score(game_id, ALEX, 1500)
        clue = clue_id(game_id, 2, 400)
        db.pick_clue(clue)
        form = await self._form(server, clue, ALEX)

        assert form.to_dict()["components"][0]["label"] == "How much will you wager? (1 to 1500)"
        assert "between 1 and 1500!" in (await self._submit(server, form, ALEX, "0")).content
        assert "wagered **1**" in (await self._submit(server, form, ALEX, "1")).content

    async def test_who_cannot_wager_is_told_why(self, server, game_id):
        clue = clue_id(game_id, 2, 400)
        replies = []
        for user_id in (BO, HOST):
            if not db.get_snapshot(game_id).in_progress:
                db.pick_clue(clue)
            press = server.interaction(user_id)
            await TriviaWagerButton(clue).callback(press)
            replies.append(press.sent[0].content)
        db.save_wager(clue, ALEX, 5)
        press = server.interaction(ALEX)
        await TriviaWagerButton(clue).callback(press)

        assert replies[0] == "Only Alex plays this Daily Double." and "not in this game" in replies[1]
        assert press.sent[0].content == trivia.TOO_LATE

    async def test_a_form_sent_too_late_changes_nothing(self, server, game_id, execute):
        clue = opened_final(execute, Database.TRIVIA, game_id, {BO: 100})
        form = trivia.WagerModal(db.get_snapshot(game_id).clue, 1000)

        reply = await self._submit(server, form, BO, "900")

        assert reply.content == trivia.TOO_LATE
        assert db.get_snapshot(game_id).clue.clue_id == clue and db.get_snapshot(game_id).answers[0].wager == 100

    async def test_the_finals_wagers_stay_secret(self, server, game_id, execute):
        skip_to(execute, Database.TRIVIA, game_id, 3)
        clue = db.get_snapshot(game_id).board[0].clue_id
        db.pick_clue(clue)
        await show_clue(server.client, game_id)

        await self._submit(server, await self._form(server, clue, BO), BO, "777")

        assert "777" not in only_post(server.thread)["embed"].description
        assert "**Wagers:**\n777 - Bo\n\nWaiting for: Alex, Cai." in only_post(server.dm)["embed"].description

    async def test_the_button_survives_a_restart(self, interaction):
        rebuilt = await TriviaWagerButton.from_custom_id(
            interaction, mock.Mock(), match_custom_id(TriviaWagerButton, "trivia_wager:31"))

        assert rebuilt.clue_id == 31


class TestFinalAnswers:
    """The Final's answer button and its form."""

    async def _form(self, server, clue, user_id):
        press = server.interaction(user_id)
        await TriviaAnswerButton(clue).callback(press)
        return press.response.send_modal.call_args.args[0]

    async def test_an_answer_is_saved_and_can_be_changed(self, server, game_id, execute):
        clue = opened_final(execute, Database.TRIVIA, game_id, {BO: 100})
        form = await self._form(server, clue, BO)
        assert form.answer.default is None
        fill(form.answer, " My  *guess* ")
        press = server.interaction(BO)

        await form.on_submit(press)

        assert press.sent[0].ephemeral and r"My \*guess\*" in press.sent[0].content
        assert "Waiting for: Alex, Cai." in only_post(server.dm)["embed"].description
        assert (await self._form(server, clue, BO)).answer.default == "My *guess*"

    async def test_only_players_who_wagered_can_answer_and_only_in_time(self, server, game_id, execute):
        clue = opened_final(execute, Database.TRIVIA, game_id, {BO: 100})
        form = await self._form(server, clue, BO)
        no_wager = server.interaction(CAI)
        await TriviaAnswerButton(clue).callback(no_wager)
        db.lock_answers(clue)
        late_press, late_form = server.interaction(BO), server.interaction(BO)
        fill(form.answer, "Late")

        await TriviaAnswerButton(clue).callback(late_press)
        await form.on_submit(late_form)

        assert no_wager.sent[0].content == "❌ Only players who wagered can answer the Final."
        assert late_press.sent[0].content == late_form.sent[0].content == trivia.TOO_LATE

    async def test_a_button_of_a_game_that_is_over_says_so(self, server, game_id, execute):
        clue = opened_final(execute, Database.TRIVIA, game_id, {BO: 100})
        db.finish_game(game_id, award_hearts=False)
        press = server.interaction(BO)

        await TriviaAnswerButton(clue).callback(press)

        assert press.sent[0].content == trivia.TOO_LATE

    async def test_a_failure_hands_the_answer_back(self, server, game_id, execute):
        clue = opened_final(execute, Database.TRIVIA, game_id, {BO: 100})
        form = await self._form(server, clue, BO)
        fill(form.answer, "Precious")
        press = server.interaction(BO)

        await form.on_error(press, ValueError("bug"))

        [file] = press.sent[0].kwargs["files"]
        assert file.fp.read() == b"Precious"

    async def test_the_button_survives_a_restart(self, interaction):
        rebuilt = await TriviaAnswerButton.from_custom_id(
            interaction, mock.Mock(), match_custom_id(TriviaAnswerButton, "trivia_answer:31"))

        assert rebuilt.clue_id == 31


class TestDrawing:
    """Keeping the posts in step with the database."""

    async def test_a_board_is_replaced_at_the_bottom_or_updated_in_place(self, server, game_id):
        await show_board(server.client, game_id)
        [first] = server.thread.posts

        await show_board(server.client, game_id)
        assert list(server.thread.posts) == [first]

        await show_board(server.client, game_id, repost=True)
        [second] = server.thread.posts
        assert second != first and db.get_playing_game().board_message_id == second
        assert only_post(server.thread)["files"][0].filename == "board.png"

    async def test_a_board_someone_deleted_is_posted_again(self, server, game_id):
        await show_board(server.client, game_id)
        server.thread.posts.clear()

        await show_board(server.client, game_id)

        assert only_post(server.thread)["files"][0].fp.read() == b"PNG"

    async def test_without_an_image_the_board_is_text(self, server, game_id):
        server.board_image.side_effect = lambda *_: None
        await show_board(server.client, game_id)
        assert "Category 1-1: 200" in only_post(server.thread)["content"] and not only_post(server.thread)["files"]

        server.thread.posts.clear()
        await show_board(server.client, game_id)            # deleted, and still without an image
        assert "Category 1-1: 200" in only_post(server.thread)["content"]

    async def test_a_deleted_clue_is_posted_again(self, server, game_id):
        open_clue(game_id)
        await show_clue(server.client, game_id)
        server.thread.posts.clear()

        await show_clue(server.client, game_id)

        assert button_labels(only_post(server.thread)["view"]) == ["BUZZ"]
        assert list(server.thread.posts) == [db.get_playing_game().clue_message_id]

    async def test_the_thread_and_the_host_are_fetched_when_not_cached(self, server, game_id):
        server.client.get_channel.side_effect = None
        server.client.get_channel.return_value = None
        server.client.get_user.side_effect = None
        server.client.get_user.return_value = None
        open_clue(game_id)

        await show_clue(server.client, game_id)
        await show_panel(server.client, game_id)

        assert server.thread.posts and server.dm.posts

    async def test_everything_is_drawn_again_after_a_restart(self, server, game_id):
        clue = open_clue(game_id)
        await show_everything(server.client, game_id)
        [old_panel] = server.dm.posts
        db.buzz(clue, BO, press_id())           # and then the bot restarts before the buzzers lock

        await show_everything(server.client, game_id)

        assert [button_labels(post["view"]) for post in server.dm.posts.values()] == [["Right", "Wrong"]]
        assert old_panel not in server.dm.posts and len(server.thread.posts) == 2

    async def test_redrawing_does_not_lock_the_finals_answers(self, server, game_id, execute):
        opened_final(execute, Database.TRIVIA, game_id, {BO: 100})

        await show_everything(server.client, game_id)

        assert db.get_snapshot(game_id).clue.status is ClueStatus.OPEN

    async def test_before_the_board_begins_only_the_panel_is_drawn(self, server):
        await show_everything(server.client, started_game(ALEX, begin=False))

        assert server.dm.posts and not server.thread.posts

    async def test_an_old_panel_that_is_gone_is_only_logged(self, server, game_id, caplog):
        db.set_panel_message(game_id, 12345)

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            await show_panel(server.client, game_id, resend=True)

        assert "could not delete the post 12345" in caplog.text and len(server.dm.posts) == 1
