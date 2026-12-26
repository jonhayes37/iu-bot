"""Tests for utils/trivia.py: reading a game file, wagers, places and prizes."""

from pathlib import Path

import pytest

from testsupport.trivia import game_text
from utils.trivia import GameFileError, NewClue, hearts_for_place, places, read_game_file, wager_limit, wager_minimum

EXAMPLE = Path(__file__).resolve().parents[2] / "docs" / "trivia" / "example.txt"


def _problems(text):
    with pytest.raises(GameFileError) as caught:
        read_game_file(text)
    return caught.value.problems


class TestReadGameFile:
    """A file with both boards and the Final becomes a game."""

    def test_a_complete_file_has_61_clues(self):
        game = read_game_file(game_text("Night 5"))

        assert (game.title, len(game.clues)) == ("Night 5", 61)
        assert game.clues[0] == NewClue(1, 1, "Category 1-1", 200, "Q1-1-200", "A1-1-200")
        assert game.clues[-1] == NewClue(3, 1, "The Final category", 0, "Final question", "Final answer")

    def test_the_example_in_the_docs_is_a_complete_game(self):
        assert len(read_game_file(EXAMPLE.read_text(encoding="utf-8")).clues) == 61

    def test_a_star_marks_a_daily_double_with_or_without_a_space(self):
        text = game_text(doubles=("1-2-400", "2-6-2000")).replace("400 | Q2-1-400", "400* | Q2-1-400")

        doubles = [(clue.round, clue.value) for clue in read_game_file(text).clues if clue.is_daily_double]

        assert doubles == [(1, 400), (2, 400), (2, 2000)]

    def test_a_media_note_is_optional(self):
        text = game_text().replace("A1-1-200", "A1-1-200 | clip 07").replace("A1-1-400", "A1-1-400 |")

        assert [clue.media for clue in read_game_file(text).clues[:3]] == ["clip 07", None, None]

    def test_both_boards_can_have_a_category_with_the_same_name(self):
        text = game_text().replace("# Category 2-3", "# Category 1-3")

        assert len(read_game_file(text).clues) == 61


class TestProblems:
    """Everything wrong with a file is named, with its line."""

    @pytest.mark.parametrize("old, new, expected", [
        ("title: Night 5", "Night 5", "Line 1: expected `title: ...`"),
        ("title: Night 5", "title:", "Line 1: the title is empty"),
        ("title: Night 5", "title: " + "x" * 81, "Line 1: the title is 81 characters, but the most is 80"),
        ("== Round 1", "== Round one", "Line 2: a round is `== Round 1`"),
        ("# Category 1-1\n", "", "Line 3: this clue comes before the round's first category"),
        ("# Category 1-1\n", "#\n", "Line 3: the category is empty"),
        ("200 | Q1-1-200", "250 | Q1-1-200", "Line 4: a round 1 clue starts with one of 200, 400, 600, 800, 1000"),
        ("200 | Q1-1-200", "Q1-1-200", "Line 4: a round 1 clue starts with one of"),
        ("200 | Q1-1-200 | A1-1-200", "200 | Q1-1-200", "Line 4: a clue is `value | clue | answer`"),
        ("Q1-1-200", "a | b | c", "Line 4: a clue is `value | clue | answer`"),
        ("| A1-1-200", "|", "Line 4: the answer is empty"),
        ("A1-1-200", "A | " + "x" * 301, "Line 4: the media note is 301 characters"),
    ])
    def test_a_line_that_cannot_be_read_is_named(self, old, new, expected):
        assert any(problem.startswith(expected) for problem in _problems(game_text().replace(old, new, 1)))

    def test_an_empty_file_lists_what_a_game_needs(self):
        assert _problems("") == [
            "There is no title. Start the file with `title: ...`.", "Round 1 has 0 categories, not 6.",
            "Round 2 has 0 categories, not 6.", "The Final needs exactly one category with one clue."]

    def test_a_missing_value_names_the_category_and_what_it_has(self):
        text = game_text().replace("600 | Q1-3-600 | A1-3-600\n", "")

        assert _problems(text) == ["Round 1, Category 1-3: needs one clue each for 200, 400, 600, 800, 1000, "
                                   "but has 200, 400, 800, 1000."]

    def test_a_category_without_clues_says_none(self):
        text = game_text().replace("== Round 2", "# Extra\n== Round 2")

        assert _problems(text) == ["Round 1 has 7 categories, not 6.",
                                   "Round 1, Extra: needs one clue each for 200, 400, 600, 800, 1000, but has none."]

    def test_too_few_daily_doubles_are_a_problem(self):
        assert _problems(game_text(doubles=("2-1-800",))) == [
            "Round 1 needs 1 Daily Double, but has 0. Mark one with `*` after its value.",
            "Round 2 needs 2 Daily Doubles, but has 1. Mark one with `*` after its value."]

    def test_too_many_daily_doubles_are_a_problem_that_names_their_lines(self):
        text = game_text(doubles=("1-1-200", "1-1-600", "2-1-800", "2-6-2000"))

        assert _problems(text) == ["Round 1 needs 1 Daily Double, but has 2. Remove a `*`: they are on lines 4, 6."]

    def test_a_daily_double_on_a_line_with_another_mistake_still_counts(self):
        problems = _problems(game_text().replace("400 * | Q1-2-400", "450 * | Q1-2-400"))

        assert not any("Daily Double" in problem for problem in problems)

    @pytest.mark.parametrize("name", ["Category 1-1", "CATEGORY  1-1"])
    def test_a_category_name_used_twice_on_a_board_is_a_problem(self, name):
        text = game_text().replace("# Category 1-2", f"# {name}")

        assert _problems(text) == [f"Line 9: this round already has a category called {' '.join(name.split())}"]


@pytest.mark.parametrize("round_number, score, limit", [
    (1, -400, 1000), (1, 600, 1000), (1, 1400, 1400), (2, 1400, 2000), (2, 5000, 5000), (3, 0, 1000), (3, 9000, 9000),
])
def test_a_wager_can_be_the_whole_score_or_the_rounds_minimum_limit(round_number, score, limit):
    assert wager_limit(round_number, score) == limit


def test_only_someone_with_points_has_to_wager_some():
    assert [wager_minimum(score) for score in (-200, 0, 1, 5000)] == [0, 0, 1, 1]


@pytest.mark.parametrize("scores, expected", [
    ([], []), ([900, 500, 100], [1, 2, 3]), ([900, 900, 100], [1, 1, 3]), ([5, 5, 5, 1], [1, 1, 1, 4]),
])
def test_equal_scores_share_a_place(scores, expected):
    assert places(scores) == expected


def test_hearts_by_place():
    assert [hearts_for_place(place) for place in (1, 2, 3, 4, 8)] == [15, 10, 5, 3, 3]
