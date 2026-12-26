"""Tests for the part of db/trivia.py that plays a clue: buzzing, ruling, wagers, the Final and undo."""

import pytest

from config import Database
from db import trivia as db
from db.trivia import BuzzResult, ClueStatus, Ruling
from testsupport.trivia import (
    ALEX, BO, CAI, buzzed, clue_id, open_clue, opened_final, press_id, rule_all, scores, skip_to, started_game
)


@pytest.fixture(name="game_id")
def _game(databases):
    databases(Database.TRIVIA)
    return started_game(ALEX, BO, CAI)


def _status(game_id):
    return db.get_snapshot(game_id).clue.status


def _waiting(game_id):
    return [answer.user_id for answer in db.get_snapshot(game_id).waiting]


def _daily_double(game_id):
    """Picks round 1's Daily Double."""
    clue = clue_id(game_id, 2, 400)
    assert db.pick_clue(clue)
    return clue


class TestPicking:
    """Choosing and posting a clue."""

    def test_a_picked_clue_is_only_for_the_host_until_it_is_posted(self, game_id):
        clue = clue_id(game_id, 1, 200)

        assert db.pick_clue(clue)
        assert _status(game_id) is ClueStatus.READING
        assert db.buzz(clue, BO, press_id()) is BuzzResult.CLOSED

        assert db.post_clue(clue)
        assert _status(game_id) is ClueStatus.OPEN
        assert not db.post_clue(clue)

    def test_one_clue_is_played_at_a_time(self, game_id):
        open_clue(game_id)

        assert not db.pick_clue(clue_id(game_id, 1, 400))

    def test_a_clue_cannot_be_played_twice(self, game_id):
        clue = open_clue(game_id)
        assert db.close_unanswered(clue)

        assert not db.pick_clue(clue)

    def test_an_unknown_clue_does_nothing(self, game_id):
        assert db.get_snapshot(game_id).clue is None
        assert not db.pick_clue(9999)
        assert not db.post_clue(9999) and not db.lock_answers(9999) and not db.undo(9999)

    def test_nothing_happens_in_a_game_that_is_over(self, game_id):
        clue = open_clue(game_id)
        db.finish_game(game_id, award_hearts=False)

        assert db.buzz(clue, BO, press_id()) is BuzzResult.CLOSED
        assert not db.close_unanswered(clue)


class TestSkippingClues:
    """Closing clues nobody has picked, to get further along."""

    def test_the_highest_values_are_left(self, game_id):
        open_clue(game_id, 6, 1000)
        buzzed(db.get_playing_game().current_clue_id, ALEX)
        rule_all(game_id, Ruling.RIGHT)

        assert db.skip_clues(game_id, 2) == 27

        board = db.get_snapshot(game_id).board
        assert [(clue.category_position, clue.value) for clue in board if clue.status is ClueStatus.HIDDEN] == [
            (4, 1000), (5, 1000)]
        assert scores(game_id)[ALEX] == 1000

    def test_skipping_every_clue_goes_to_the_next_round_and_never_past_the_final(self, game_id):
        assert db.skip_clues(game_id, 0) == 30 and db.get_snapshot(game_id).round == 2
        assert db.skip_clues(game_id, 0) == 30 and db.get_snapshot(game_id).round == 3
        assert db.skip_clues(game_id, 0) is None and not db.get_snapshot(game_id).is_over

    def test_nothing_is_skipped_when_enough_are_already_gone(self, game_id):
        db.skip_clues(game_id, 3)

        assert db.skip_clues(game_id, 3) == 0 and db.skip_clues(game_id, 10) == 0

    def test_a_clue_being_played_is_never_skipped(self, game_id):
        open_clue(game_id)

        assert db.skip_clues(game_id, 0) is None and _status(game_id) is ClueStatus.OPEN

    def test_only_a_game_being_played_can_skip(self, game_id):
        db.finish_game(game_id, False)

        assert db.skip_clues(game_id, 0) is None


def test_clues_cannot_be_skipped_before_the_board_begins(databases):
    databases(Database.TRIVIA)

    assert db.skip_clues(started_game(ALEX, begin=False), 0) is None


class TestBuzzing:
    """Who gets to answer, and in what order."""

    def test_the_order_is_when_discord_got_the_press_not_when_the_bot_did(self, game_id):
        clue = open_clue(game_id)

        assert db.buzz(clue, BO, press_id(300)) is BuzzResult.BUZZED
        assert db.buzz(clue, CAI, press_id(200)) is BuzzResult.BUZZED
        assert db.buzz(clue, ALEX, press_id(100)) is BuzzResult.BUZZED

        assert _waiting(game_id) == [ALEX, CAI, BO]

    def test_nobody_buzzes_twice(self, game_id):
        clue = open_clue(game_id)
        db.buzz(clue, BO, press_id())

        assert db.buzz(clue, BO, press_id()) is BuzzResult.ALREADY_BUZZED

    def test_only_players_can_buzz(self, game_id):
        assert db.buzz(open_clue(game_id), 999, press_id()) is BuzzResult.NOT_A_PLAYER

    def test_the_buzzers_lock_once_someone_is_waiting(self, game_id):
        clue = open_clue(game_id)
        assert not db.lock_answers(clue)            # nobody has buzzed

        db.buzz(clue, BO, press_id())
        assert db.lock_answers(clue)

        assert db.buzz(clue, CAI, press_id()) is BuzzResult.CLOSED


class TestRuling:
    """What Right and Wrong do."""

    def test_right_scores_the_value_and_gives_the_pick(self, game_id):
        clue = open_clue(game_id, value=600)
        buzzed(clue, BO, CAI)

        assert db.rule(clue, BO, Ruling.RIGHT)

        snapshot = db.get_snapshot(game_id)
        assert (snapshot.clue.status, snapshot.game.picker_id) == (ClueStatus.DONE, BO)
        assert scores(game_id) == {ALEX: 0, BO: 600, CAI: 0}

    def test_wrong_costs_nothing_and_the_next_fastest_is_up(self, game_id):
        clue = open_clue(game_id)
        buzzed(clue, BO, CAI)

        assert db.rule(clue, BO, Ruling.WRONG)

        assert (_status(game_id), _waiting(game_id)) == (ClueStatus.JUDGING, [CAI])
        assert scores(game_id)[BO] == 0

    def test_a_double_tap_does_not_rule_on_the_next_player(self, game_id):
        clue = open_clue(game_id)
        buzzed(clue, BO, CAI)

        assert db.rule(clue, BO, Ruling.WRONG)
        assert not db.rule(clue, BO, Ruling.WRONG)

        assert _waiting(game_id) == [CAI]

    def test_the_buzzers_reopen_for_those_who_have_not_answered(self, game_id):
        clue = open_clue(game_id)
        buzzed(clue, BO)
        rule_all(game_id, Ruling.WRONG)

        assert _status(game_id) is ClueStatus.OPEN
        assert db.buzz(clue, BO, press_id()) is BuzzResult.ALREADY_BUZZED
        assert db.buzz(clue, CAI, press_id()) is BuzzResult.BUZZED

    def test_the_clue_ends_when_everyone_has_been_wrong(self, game_id):
        buzzed(open_clue(game_id), BO, CAI, ALEX)
        rule_all(game_id, Ruling.WRONG, Ruling.WRONG, Ruling.WRONG)

        snapshot = db.get_snapshot(game_id)
        assert (snapshot.clue.status, snapshot.game.picker_id) == (ClueStatus.DONE, ALEX)

    def test_nothing_can_be_ruled_while_the_buzzers_are_open(self, game_id):
        clue = open_clue(game_id)
        db.buzz(clue, BO, press_id())

        assert not db.rule(clue, BO, Ruling.RIGHT)

    def test_nobody_got_it_waits_for_anyone_who_has_buzzed(self, game_id):
        clue = open_clue(game_id)
        db.buzz(clue, BO, press_id())

        assert not db.close_unanswered(clue)


class TestDailyDouble:
    """The clue only its picker plays, for a wager."""

    def test_only_the_picker_wagers_and_only_within_the_limit(self, game_id):
        clue = _daily_double(game_id)

        assert _status(game_id) is ClueStatus.WAGERING
        assert not db.post_clue(clue)               # the wager comes first
        assert not db.save_wager(clue, BO, 100)
        assert not db.save_wager(clue, ALEX, 1001) and not db.save_wager(clue, ALEX, -1)
        assert db.save_wager(clue, ALEX, 1000)
        assert not db.save_wager(clue, ALEX, 5)     # it can't be changed once it's in

    @pytest.mark.parametrize("ruling, score", [(Ruling.RIGHT, 700), (Ruling.WRONG, -700)])
    def test_the_wager_is_won_or_lost_and_the_picker_picks_again(self, game_id, ruling, score):
        clue = _daily_double(game_id)
        db.save_wager(clue, ALEX, 700)
        assert db.post_clue(clue)

        assert (_status(game_id), _waiting(game_id)) == (ClueStatus.JUDGING, [ALEX])
        assert db.buzz(clue, BO, press_id()) is BuzzResult.CLOSED
        assert db.rule(clue, ALEX, ruling)

        snapshot = db.get_snapshot(game_id)
        assert (snapshot.clue.status, snapshot.game.picker_id) == (ClueStatus.DONE, ALEX)
        assert scores(game_id)[ALEX] == score


class TestFinal:
    """Everyone wagers, answers in secret and is ruled on from the lowest score up."""

    def _to_final(self, execute, game_id):
        skip_to(execute, Database.TRIVIA, game_id, 3)
        clue = db.get_snapshot(game_id).board[0].clue_id
        assert db.pick_clue(clue)
        return clue

    def test_wagers_can_change_until_the_clue_is_posted(self, game_id, execute):
        clue = self._to_final(execute, game_id)
        assert not db.post_clue(clue)               # nobody has wagered
        assert not db.save_wager(clue, 999, 5)      # not a player

        assert db.save_wager(clue, BO, 100) and db.save_wager(clue, BO, 250)
        assert db.post_clue(clue)

        assert not db.save_wager(clue, BO, 0)
        assert db.get_snapshot(game_id).answers[0].wager == 250

    def test_answers_can_change_until_they_are_locked(self, game_id, execute):
        clue = opened_final(execute, Database.TRIVIA, game_id, {BO: 100})

        assert not db.save_response(clue, CAI, "No wager")
        assert db.save_response(clue, BO, "First") and db.save_response(clue, BO, "Second")
        assert db.buzz(clue, BO, press_id()) in (BuzzResult.CLOSED, BuzzResult.ALREADY_BUZZED)
        assert not db.close_unanswered(clue)
        assert db.lock_answers(clue)

        assert not db.save_response(clue, BO, "Third")
        assert db.get_snapshot(game_id).answers[0].response == "Second"

    def test_the_lowest_score_is_ruled_on_first_and_only_wagers_count(self, game_id, execute):
        db.adjust_score(game_id, ALEX, 900)
        db.adjust_score(game_id, BO, 300)
        clue = opened_final(execute, Database.TRIVIA, game_id, {ALEX: 900, BO: 300, CAI: 1000})
        db.lock_answers(clue)

        assert _waiting(game_id) == [CAI, BO, ALEX]
        rule_all(game_id, Ruling.WRONG, Ruling.RIGHT)
        assert _status(game_id) is ClueStatus.JUDGING
        rule_all(game_id, Ruling.WRONG)

        assert scores(game_id) == {ALEX: 0, BO: 600, CAI: -1000}
        assert db.get_snapshot(game_id).is_over


class TestUndo:
    """Taking back the last step."""

    def test_a_right_ruling_takes_back_the_points_and_the_pick(self, game_id):
        clue = open_clue(game_id)
        buzzed(clue, BO, CAI)
        rule_all(game_id, Ruling.RIGHT)

        assert db.undo(clue)

        assert scores(game_id)[BO] == 0
        assert db.get_snapshot(game_id).game.picker_id == ALEX
        assert (_status(game_id), _waiting(game_id)) == (ClueStatus.JUDGING, [BO, CAI])

    def test_only_the_last_ruling_is_taken_back(self, game_id):
        clue = open_clue(game_id)
        buzzed(clue, BO, CAI)
        rule_all(game_id, Ruling.WRONG, Ruling.WRONG)       # which reopens the buzzers

        assert db.undo(clue)

        assert _waiting(game_id) == [CAI]
        assert [answer.user_id for answer in db.get_snapshot(game_id).ruled] == [BO]

    def test_nobody_got_it_reopens_the_buzzers(self, game_id):
        clue = open_clue(game_id)
        buzzed(clue, BO)
        rule_all(game_id, Ruling.WRONG)
        db.close_unanswered(clue)

        assert db.undo(clue)

        assert _status(game_id) is ClueStatus.OPEN
        assert [answer.user_id for answer in db.get_snapshot(game_id).ruled] == [BO]

    def test_a_clue_picked_by_mistake_goes_back_on_the_board(self, game_id):
        clue = _daily_double(game_id)
        db.save_wager(clue, ALEX, 100)

        assert db.undo(clue)

        snapshot = db.get_snapshot(game_id)
        assert snapshot.clue is None and scores(game_id)[ALEX] == 0
        assert db.pick_clue(clue) and not db.get_snapshot(game_id).answers

    def test_there_is_nothing_to_undo_before_the_first_ruling(self, game_id):
        clue = open_clue(game_id)
        assert not db.undo(clue)

        buzzed(clue, BO)
        assert not db.undo(clue)

    def test_a_daily_double_goes_back_to_its_picker(self, game_id):
        clue = _daily_double(game_id)
        db.save_wager(clue, ALEX, 500)
        db.post_clue(clue)
        db.rule(clue, ALEX, Ruling.WRONG)

        assert db.undo(clue)

        assert (_status(game_id), _waiting(game_id), scores(game_id)[ALEX]) == (ClueStatus.JUDGING, [ALEX], 0)

    def test_the_finals_wagers_are_never_wiped(self, game_id, execute):
        skip_to(execute, Database.TRIVIA, game_id, 3)
        clue = db.get_snapshot(game_id).board[0].clue_id
        db.pick_clue(clue)
        db.save_wager(clue, BO, 100)

        assert not db.undo(clue)
        assert db.get_snapshot(game_id).answers

    def test_answers_locked_too_early_can_be_unlocked(self, game_id, execute):
        clue = opened_final(execute, Database.TRIVIA, game_id, {BO: 100})
        db.lock_answers(clue)

        assert db.undo(clue)

        assert _status(game_id) is ClueStatus.OPEN and db.save_response(clue, BO, "In time")

    def test_an_earlier_clue_cannot_be_undone_once_another_is_picked(self, game_id):
        clue = open_clue(game_id)
        buzzed(clue, BO)
        rule_all(game_id, Ruling.RIGHT)
        db.pick_clue(clue_id(game_id, 1, 400))

        assert not db.undo(clue)
        assert scores(game_id)[BO] == 200
