"""Tests for db/trivia.py: loading, starting, joining and finishing a game."""

import sqlite3

import pytest

from config import Database
from db import trivia as db
from db.trivia import GameStatus, JoinResult, Ruling, SaveGameResult, StartResult
from testsupport.trivia import (
    ALEX, BO, CAI, HOST, buzzed, game_text, open_clue, rule_all, scores, skip_to, started_game
)
from utils.trivia import read_game_file


@pytest.fixture(name="_databases", autouse=True)
def _trivia_databases(databases):
    databases(Database.TRIVIA, Database.MERCH)


class TestSaveGame:
    """Uploading a game."""

    def test_a_new_game_is_ready_with_all_its_clues(self, query):
        assert db.save_game(read_game_file(game_text())) is SaveGameResult.ADDED

        [game] = db.get_games(GameStatus.READY)
        assert game.title == "Night 5"
        assert query(Database.TRIVIA, "SELECT COUNT(*) FROM trivia_clues WHERE status = 'hidden'")[0][0] == 61

    def test_the_same_title_replaces_a_game_that_has_not_started(self, query):
        db.save_game(read_game_file(game_text("Night 5")))

        result = db.save_game(read_game_file(game_text("night 5").replace("Q1-1-200", "Fixed")))

        assert result is SaveGameResult.REPLACED
        assert query(Database.TRIVIA, "SELECT COUNT(*) FROM trivia_clues")[0][0] == 61
        assert query(Database.TRIVIA, "SELECT COUNT(*) FROM trivia_clues WHERE clue = 'Fixed'")[0][0] == 1

    def test_a_game_that_has_started_is_never_replaced(self):
        game_id = started_game(ALEX)

        assert db.save_game(read_game_file(game_text())) is SaveGameResult.ALREADY_PLAYED
        assert db.get_playing_game().game_id == game_id


class TestStarting:
    """Opening a game and joining it."""

    def test_only_one_game_is_played_at_a_time(self):
        started_game(ALEX)
        db.save_game(read_game_file(game_text("Another")))
        [another] = db.get_games(GameStatus.READY)

        assert db.start_game(another.game_id, HOST, 500) is StartResult.ANOTHER_IS_PLAYING

    def test_an_unknown_game_cannot_start(self):
        assert db.start_game(99, HOST, 500) is StartResult.NOT_READY
        assert db.get_snapshot(99) is None

    def test_a_start_that_failed_can_be_taken_back(self):
        game_id = started_game(ALEX, begin=False)

        db.undo_start(game_id)

        assert db.get_playing_game() is None
        assert db.start_game(game_id, HOST, 500) is StartResult.STARTED
        assert not db.get_snapshot(game_id).players

    def test_up_to_eight_can_join_and_each_only_once(self):
        game_id = started_game(*range(1, 8), begin=False)

        assert db.join_game(game_id, 1, "One") is JoinResult.ALREADY_IN
        assert db.join_game(game_id, 8, "Eight") is JoinResult.JOINED
        assert db.join_game(game_id, 9, "Nine") is JoinResult.FULL
        assert [player.user_id for player in db.get_snapshot(game_id).players] == list(range(1, 9))

    def test_nobody_can_join_a_game_that_is_over(self):
        game_id = started_game(ALEX)
        db.finish_game(game_id, award_hearts=False)

        assert db.join_game(game_id, BO, "Bo") is JoinResult.NOT_PLAYING

    def test_the_first_picker_is_drawn_from_the_players_once(self):
        game_id = started_game(begin=False)
        assert not db.begin_first_board(game_id)            # nobody has joined
        db.join_game(game_id, BO, "Bo")

        assert db.begin_first_board(game_id)
        assert not db.begin_first_board(game_id)
        assert db.get_snapshot(game_id).game.picker_id == BO

    def test_no_clue_can_be_picked_before_the_board_begins(self):
        game_id = started_game(ALEX, begin=False)

        assert not db.pick_clue(db.get_snapshot(game_id).board[0].clue_id)

    def test_the_host_and_the_posts_are_remembered(self):
        game_id = started_game(ALEX)

        db.set_host(game_id, 9)
        db.set_board_message(game_id, 11)
        db.set_clue_message(game_id, 12)
        db.set_panel_message(game_id, 13)

        game = db.get_playing_game()
        assert (game.host_id, game.board_message_id, game.clue_message_id, game.panel_message_id) == (9, 11, 12, 13)


class TestRounds:
    """Which board is being played."""

    def test_the_next_round_begins_when_every_clue_is_done(self, execute):
        game_id = started_game(ALEX)
        assert db.get_snapshot(game_id).round == 1

        skip_to(execute, Database.TRIVIA, game_id, 2)

        snapshot = db.get_snapshot(game_id)
        assert (snapshot.round, len(snapshot.board), snapshot.is_over) == (2, 30, False)

    def test_a_clue_from_a_later_round_cannot_be_picked(self, query):
        started_game(ALEX)
        [row] = query(Database.TRIVIA, "SELECT clue_id FROM trivia_clues WHERE round = 2 LIMIT 1")

        assert not db.pick_clue(row["clue_id"])

    def test_the_game_is_over_once_the_final_is_done(self, execute):
        game_id = started_game(ALEX)

        execute(Database.TRIVIA, "UPDATE trivia_clues SET status = 'done'")

        assert db.get_snapshot(game_id).is_over


class TestScores:
    """Scores are added up from rulings and adjustments."""

    def test_an_adjustment_counts_towards_the_score(self):
        game_id = started_game(ALEX, BO)
        buzzed(open_clue(game_id), BO)
        rule_all(game_id, Ruling.RIGHT)

        assert db.adjust_score(game_id, BO, 300) and db.adjust_score(game_id, ALEX, -100)

        assert scores(game_id) == {ALEX: -100, BO: 500}

    def test_only_players_can_be_adjusted(self):
        assert not db.adjust_score(started_game(ALEX), CAI, 300)


class TestFinishing:
    """Ending a game and paying hearts."""

    @staticmethod
    def _balances(query):
        return {row["user_id"]: row["balance"] for row in query(Database.MERCH, "SELECT * FROM users")}

    def test_hearts_are_paid_by_place(self, query):
        game_id = started_game(ALEX, BO, CAI, 4, 5)
        for user_id, points in ((ALEX, 200), (BO, 900), (CAI, 500), (5, -100)):
            db.adjust_score(game_id, user_id, points)

        standings = db.finish_game(game_id, award_hearts=True)

        assert [(s.place, s.user_id, s.hearts) for s in standings] == [
            (1, BO, 15), (2, CAI, 10), (3, ALEX, 5), (4, 4, 3), (5, 5, 3)]
        assert self._balances(query) == {BO: 15, CAI: 10, ALEX: 5, 4: 3, 5: 3}
        assert query(Database.MERCH, "SELECT reason FROM transactions WHERE receiver_id = ?", BO)[0]["reason"] == \
            f"Place 1 in **Night 5** [trivia:{game_id}]"
        assert db.get_snapshot(game_id).game.hearts_awarded

    def test_a_tie_pays_both_the_higher_prize(self, query):
        game_id = started_game(ALEX, BO, CAI)
        db.adjust_score(game_id, ALEX, 100)
        db.adjust_score(game_id, BO, 100)

        db.finish_game(game_id, award_hearts=True)

        assert self._balances(query) == {ALEX: 15, BO: 15, CAI: 5}

    def test_finishing_twice_pays_once(self, query):
        game_id = started_game(ALEX)

        assert db.finish_game(game_id, award_hearts=True)
        assert db.finish_game(game_id, award_hearts=True) is None

        assert self._balances(query) == {ALEX: 15}

    def test_a_game_can_end_without_hearts(self, query):
        game_id = started_game(ALEX)

        [standing] = db.finish_game(game_id, award_hearts=False)

        assert standing.user_id == ALEX and not self._balances(query)
        assert not db.get_snapshot(game_id).game.hearts_awarded

    def test_the_game_goes_on_when_the_hearts_cannot_be_paid(self, monkeypatch, tmp_path):
        game_id = started_game(ALEX)
        monkeypatch.setenv("DB_PATH_MERCH", str(tmp_path / "empty.db"))

        with pytest.raises(sqlite3.Error):
            db.finish_game(game_id, award_hearts=True)

        assert db.get_playing_game().game_id == game_id
