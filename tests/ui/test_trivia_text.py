"""Tests for ui/trivia_text.py: what players and the host read at each step."""

from datetime import datetime, timezone

import pytest

from config import Database
from db import trivia as db
from db.trivia import Ruling
from testsupport.trivia import (
    ALEX, BO, CAI, buzzed, clue_id, open_clue, opened_final, rule_all, skip_to, started_game
)
from ui.trivia import MAX_FINAL_ANSWER_LENGTH
from ui.trivia_text import clue_embed, hearts_announcement, lobby_embed, panel_embed, standings_embed


@pytest.fixture(name="game_id")
def _game(databases):
    databases(Database.TRIVIA)
    return started_game(ALEX, BO, CAI)


def _clue(game_id, **kwargs):
    embed = clue_embed(db.get_snapshot(game_id), **kwargs)
    return embed and f"{embed.title}\n{embed.description}"


def _panel(game_id, category=None):
    return panel_embed(db.get_snapshot(game_id), category).description


class TestClue:
    """The post players see. The answer must not show before the clue is over."""

    def test_there_is_none_until_the_host_posts_it(self, game_id):
        assert _clue(game_id) is None

        db.pick_clue(clue_id(game_id, 1, 200))

        assert _clue(game_id) is None

    def test_an_open_clue_shows_only_the_question(self, game_id):
        open_clue(game_id)

        assert _clue(game_id) == "Category 1-1 for 200\nQ1-1-200\n"

    def test_the_queue_shows_who_is_up_and_how_far_behind_the_others_were(self, game_id):
        buzzed(open_clue(game_id), BO, CAI, ALEX)

        text = _clue(game_id)

        assert "🎤 **Bo** is up!\nNext: Cai (+0.10s), Alex (+0.20s)" in text
        assert "A1-1-200" not in text

    def test_reopened_buzzers_say_who_was_wrong(self, game_id):
        buzzed(open_clue(game_id), BO)
        rule_all(game_id, Ruling.WRONG)

        text = _clue(game_id)

        assert "❌ **Bo**\n🔔 Buzzers are open again" in text and "A1-1-200" not in text

    def test_a_clue_someone_got_shows_the_points_and_the_answer(self, game_id):
        buzzed(open_clue(game_id), BO)
        rule_all(game_id, Ruling.RIGHT)

        assert _clue(game_id).endswith("✅ **Bo** +200\n**Answer: A1-1-200**")

    def test_a_clue_nobody_tried(self, game_id):
        db.close_unanswered(open_clue(game_id))

        assert _clue(game_id).endswith("Nobody got it.\n**Answer: A1-1-200**")

    def test_a_daily_double_from_wager_to_ruling(self, game_id):
        clue = clue_id(game_id, 2, 400)
        db.pick_clue(clue)
        assert "⭐ Daily Double! Category 1-2 for 400" in _clue(game_id)
        assert "Wager up to **1000**" in _clue(game_id) and "Q1-2-400" not in _clue(game_id)

        db.save_wager(clue, ALEX, 700)
        assert "**Alex** wagers **700**" in _clue(game_id) and "Q1-2-400" not in _clue(game_id)

        db.post_clue(clue)
        assert "Q1-2-400" in _clue(game_id) and "**Alex** is up, for **700**" in _clue(game_id)

        db.rule(clue, ALEX, Ruling.WRONG)
        assert "❌ **Alex** -700" in _clue(game_id)


class TestFinalClue:
    """The Final's post."""

    def test_nothing_but_the_category_shows_while_wagering(self, game_id, execute):
        skip_to(execute, Database.TRIVIA, game_id, 3)
        db.pick_clue(db.get_snapshot(game_id).board[0].clue_id)

        text = _clue(game_id)

        assert text.startswith("🏁 Final: The Final category") and "Final question" not in text

    def test_the_countdown_and_then_each_answer_once_it_is_judged(self, game_id, execute):
        clue = opened_final(execute, Database.TRIVIA, game_id, {BO: 100, CAI: 200})
        db.save_response(clue, BO, "Guess_Bo")
        until = datetime(2026, 12, 26, tzinfo=timezone.utc)
        assert f"⏳ Answer <t:{int(until.timestamp())}:R>" in _clue(game_id, answer_by=until)
        assert "⏳ Send your answer." in _clue(game_id) and "Guess" not in _clue(game_id)

        db.lock_answers(clue)
        assert _clue(game_id).endswith("Final question\n\n⏳ Time is up!")

        rule_all(game_id, Ruling.RIGHT)
        text = _clue(game_id)
        assert text.endswith("⏳ Time is up!\n✅ **Bo** said “Guess\\_Bo” +100") and "Final answer" not in text

        rule_all(game_id, Ruling.WRONG)
        text = _clue(game_id)
        assert r"✅ **Bo** said “Guess\_Bo” +100" in text and "❌ **Cai** said “(no answer)” -200" in text
        assert text.endswith("**Answer: Final answer**") and "Time is up" not in text


class TestPanel:
    """The host's view, which has the answer and what to do next."""

    def test_between_clues_it_says_who_picks(self, game_id):
        assert "**Round 1:** **Alex** picks." in _panel(game_id)
        assert "**Category 1-3** for how much?" in _panel(game_id, category=3)
        assert "**Scores:**\n0 - Alex\n0 - Bo\n0 - Cai" in _panel(game_id)

    def test_a_clue_to_read_shows_the_answer_and_the_media_note(self, game_id, execute):
        clue = clue_id(game_id, 1, 200)
        execute(Database.TRIVIA, "UPDATE trivia_clues SET media = 'clip 07' WHERE clue_id = ?", clue)
        db.pick_clue(clue)

        text = _panel(game_id)

        assert "**Clue:** Q1-1-200\n**Answer:** A1-1-200\n**Media:** clip 07" in text
        assert "Read it out" in text

    def test_open_buzzers_list_who_has_tried(self, game_id):
        clue = open_clue(game_id)
        assert "🔔 The buzzers are open." in _panel(game_id) and "Already tried" not in _panel(game_id)

        buzzed(clue, BO)
        assert "🎤 **Bo** is up!" in _panel(game_id)
        rule_all(game_id, Ruling.WRONG)
        assert "Already tried: Bo." in _panel(game_id)

    def test_a_daily_double(self, game_id):
        clue = clue_id(game_id, 2, 400)
        db.pick_clue(clue)
        assert "**⭐ Daily Double: Category 1-2 for 400**" in _panel(game_id)
        assert "Waiting for **Alex** to wager." in _panel(game_id)

        db.save_wager(clue, ALEX, 50)
        assert "**Alex** wagered **50**. Read it out" in _panel(game_id)

    def test_the_final_lists_wagers_and_who_is_still_to_answer(self, game_id, execute):
        skip_to(execute, Database.TRIVIA, game_id, 3)
        assert "Open the Final" in _panel(game_id)
        clue = db.get_snapshot(game_id).board[0].clue_id
        db.pick_clue(clue)
        assert "**Wagers:** none yet" in _panel(game_id)
        db.save_wager(clue, BO, 5)
        assert "**Wagers:**\n5 - Bo\n\nWaiting for: Alex, Cai." in _panel(game_id)

        db.save_wager(clue, ALEX, 0)
        db.save_wager(clue, CAI, 900)
        assert "**Wagers:**\n900 - Cai\n5 - Bo\n0 - Alex\n\nEveryone is in!" in _panel(game_id)
        db.post_clue(clue)
        db.save_response(clue, BO, "x")
        assert "0 - Alex\n\nWaiting for: Alex, Cai.\nThe answers lock when time is up" in _panel(game_id)

        db.lock_answers(clue)
        assert ("after you judge it)\n👉 **Alex** said “(no answer)”\n▫️ **Bo** said “x”\n"
                "▫️ **Cai** said “(no answer)”\n") in _panel(game_id)
        rule_all(game_id, Ruling.WRONG)
        assert "❌ **Alex** said “(no answer)”\n👉 **Bo** said “x”\n▫️ **Cai**" in _panel(game_id)
        rule_all(game_id, *[Ruling.RIGHT] * 2)
        assert "That was the Final." in _panel(game_id)


def test_the_longest_final_fits_in_one_post(databases, execute):
    databases(Database.TRIVIA)
    players = range(1, 9)
    game_id = started_game(*players)
    execute(Database.TRIVIA, "UPDATE trivia_players SET name = ?", "n" * 32)
    execute(Database.TRIVIA, "UPDATE trivia_clues SET clue = ?, answer = ?, media = ?, category = ? WHERE round = 3",
            "c" * 1000, "a" * 300, "m" * 300, "g" * 40)
    clue = opened_final(execute, Database.TRIVIA, game_id, dict.fromkeys(players, 1000))
    for user_id in players:
        db.save_response(clue, user_id, "r" * MAX_FINAL_ANSWER_LENGTH)
    db.lock_answers(clue)
    longest = [len(_panel(game_id))]
    for _ in players:
        rule_all(game_id, Ruling.WRONG)
        longest += [len(_panel(game_id)), len(_clue(game_id))]

    assert max(longest) <= 4096


def test_the_panel_lists_who_has_joined_before_the_start(databases):
    databases(Database.TRIVIA)
    game_id = started_game(begin=False)
    assert "**Joined (0):** nobody" in _panel(game_id) and "**Scores:** none yet" in _panel(game_id)

    db.join_game(game_id, BO, "Bo_o")

    assert r"**Joined (1):** Bo\_o" in _panel(game_id)


def test_the_lobby_post(game_id):
    embed = lobby_embed("Night 5", db.get_snapshot(game_id).players)

    assert embed.title == "🎤 Night 5"
    assert embed.description == ("Press **Join** to play. The host will start the game when everyone is in.\n\n"
                                 "**Players:** Alex, Bo, Cai")
    assert lobby_embed("Night 5", []).description.endswith("\n**Players:** ")


def test_the_final_standings_with_and_without_hearts(game_id):
    db.adjust_score(game_id, BO, 500)
    db.join_game(game_id, 4, "Dee")
    db.adjust_score(game_id, ALEX, 100)
    db.adjust_score(game_id, 4, -5)
    standings = db.get_standings(game_id)

    assert standings_embed("Night 5", standings, True).description == (
        "🥇 **Bo**: 500 · +15 💜\n🥈 **Alex**: 100 · +10 💜\n🥉 **Cai**: 0 · +5 💜\n4. **Dee**: -5 · +3 💜")
    assert "💜" not in standings_embed("Night 5", standings, False).description
    assert standings_embed("Night 5", [], True).description == "Nobody played."
    assert hearts_announcement("Night 5", standings).splitlines()[1::3] == [
        f"🥇 <@{BO}>: 15 hearts", "• <@4>: 3 hearts"]


def test_the_longest_clue_fits_in_discords_limits(game_id, execute):
    execute(Database.TRIVIA, "UPDATE trivia_clues SET clue = ?, answer = ?, media = ?", "c" * 1000, "a" * 300,
            "m" * 300)
    for user_id in range(1, 6):
        db.join_game(game_id, user_id, "n" * 32)
    players = [player.user_id for player in db.get_snapshot(game_id).players]
    clue = opened_final(execute, Database.TRIVIA, game_id, {user_id: 0 for user_id in players})
    for user_id in players:
        db.save_response(clue, user_id, "*" * 100)          # every character is escaped
    db.lock_answers(clue)
    rule_all(game_id, *[Ruling.WRONG] * len(players))

    assert len(players) == 8
    assert len(clue_embed(db.get_snapshot(game_id)).description) <= 4096
    assert len(_panel(game_id)) <= 4096
