"""Tests for ui/trivia_board.py: the board as an image, and as text when there is no image."""

import io
import re
from unittest import mock

import pytest

from config import Database
from db import trivia as db
from db.trivia import Ruling, Standing
from testsupport.trivia import (
    ALEX, BO, buzzed, game_text, make_server, open_clue, rule_all, skip_to, started_game
)
from ui import bracket_renderer, trivia_board
from ui.trivia_board import board_image, board_text, preview_image, profile_pictures, results_image
from utils.trivia import places, read_game_file


@pytest.fixture(name="render")
def _render(monkeypatch, databases):
    databases(Database.TRIVIA)
    fake = mock.AsyncMock(side_effect=lambda *_, **__: io.BytesIO(b"PNG"))
    monkeypatch.setattr(bracket_renderer, "render_html_to_image", fake)
    return fake


def _page(render):
    """The HTML and size of the last image."""
    return render.call_args.args


def _players(html):
    return re.findall(r'<div class="player ([\w ]*)">.*?<span>(.*?)</span><b>(-?\d+)</b>', html, re.DOTALL)


class TestBoardImage:
    """What the picture shows."""

    async def test_it_shows_what_is_left_what_is_live_and_the_scores(self, render):
        game_id = started_game(ALEX, BO)
        buzzed(open_clue(game_id, 1, 600), BO)
        rule_all(game_id, Ruling.RIGHT)
        db.pick_clue(db.get_snapshot(game_id).board[0].clue_id)

        assert (await board_image(db.get_snapshot(game_id), {})).read() == b"PNG"

        html = _page(render)[0]
        clues = re.findall(r'<div class="clue (\w*)">(\d*)</div>', html)
        assert len(clues) == 30
        assert [clue for clue in clues if clue[0]] == [("live", "200"), ("done", "")]
        assert html.count('class="category"') == 6 and "Category 1-6" in html
        assert _players(html) == [("", "Alex", "0"), ("picker", "Bo", "600")]
        assert render.call_args.kwargs == {"wait_until": "load"}

    @pytest.mark.parametrize("players, height, per_row", [(1, 1024, 3), (3, 1024, 3), (4, 1024, 4), (5, 1134, 4),
                                                          (8, 1134, 4)])
    async def test_scores_go_four_to_a_row_and_the_image_grows(self, render, players, height, per_row):
        game_id = started_game(*range(1, players + 1))

        await board_image(db.get_snapshot(game_id), {})

        html, width, actual = _page(render)
        assert (width, actual) == (1500, height)
        assert len(_players(html)) == players
        assert f"/ {per_row});" in html

    async def test_the_final_shows_only_its_category(self, render, execute):
        game_id = started_game(ALEX)
        skip_to(execute, Database.TRIVIA, game_id, 3)

        await board_image(db.get_snapshot(game_id), {})

        html = _page(render)[0]
        assert "<span>The Final category</span>" in html
        assert 'class="clue' not in html and "Final question" not in html

    async def test_a_player_has_a_picture_or_their_first_letter(self, render):
        game_id = started_game(ALEX, BO)

        await board_image(db.get_snapshot(game_id), {ALEX: "data:image/png;base64,QQ=="})

        html = _page(render)[0]
        assert html.count("<img") == 1 and 'src="data:image/png;base64,QQ=="' in html
        assert '<i class="picture">B</i>' in html

    async def test_names_are_escaped(self, render):
        game_id = started_game(ALEX)
        db.join_game(game_id, BO, "<script>x</script>")

        await board_image(db.get_snapshot(game_id), {})

        assert "<script>" not in _page(render)[0]


async def test_the_preview_shows_a_round_without_scores_or_clues(render):
    await preview_image(read_game_file(game_text()).clues, 2)

    html, _, height = _page(render)
    assert "Category 2-1" in html and "Category 1-1" not in html and "Q2-1-400" not in html
    assert re.findall(r'<div class="clue (\w*)">(\d*)</div>', html)[:7] == [("", "400")] * 6 + [("", "800")]
    assert height == 906 and not _players(html)


class TestResultsImage:
    """The podium at the end."""

    @staticmethod
    def _standings(*scores):
        return [Standing(place, number, f"P{number}", score, 3)
                for number, (place, score) in enumerate(zip(places(scores), scores), start=1)]

    async def test_it_goes_from_first_to_last_and_the_top_three_stand_higher(self, render):
        image = await results_image("Night <5>", self._standings(900, 700, 500, 300, 100), True, {1: "data:x"})

        html, width, height = _page(render)
        assert image.read() == b"PNG" and (width, height) == (1500, 1000)
        assert _players(html) == [("top first", "P1", "900"), ("top second", "P2", "700"),
                                  ("top third", "P3", "500"), ("", "P4", "300"), ("", "P5", "100")]
        assert html.count("+3 💜") == 5 and html.count("<img") == 1 and "Night &lt;5&gt;" in html

    async def test_equal_scores_stand_equally_high_and_hearts_only_show_when_awarded(self, render):
        await results_image("Night 5", self._standings(900, 900, 500), False, {})

        html = _page(render)[0]
        assert [player[0] for player in _players(html)] == ["top first", "top first", "top third"]
        assert "💜" not in html


class TestProfilePictures:
    """Loading the pictures that go in the images."""

    @pytest.fixture(name="guild", autouse=True)
    def _guild(self, monkeypatch):
        monkeypatch.setattr(trivia_board, "_pictures", {})
        return make_server().guild

    async def test_a_picture_is_loaded_once(self, guild):
        first = await profile_pictures(guild, [ALEX, BO])
        await profile_pictures(guild, [ALEX])

        assert first == dict.fromkeys((ALEX, BO), "data:image/png;base64,cGljdHVyZQ==")
        guild.get_member(ALEX).display_avatar.replace.return_value.read.assert_awaited_once()

    async def test_someone_who_left_or_whose_picture_fails_has_none(self, guild, caplog):
        guild.get_member(BO).display_avatar.replace.return_value.read.side_effect = OSError("offline")

        assert set(await profile_pictures(guild, [ALEX, BO, 999])) == {ALEX}
        assert "could not load the profile picture" in caplog.text


@pytest.mark.usefixtures("render")
class TestBoardText:
    """The version used when the image can't be made."""

    def test_it_lists_what_is_left_and_the_scores(self):
        game_id = started_game(ALEX, BO)
        db.close_unanswered(open_clue(game_id, 1, 200))

        lines = board_text(db.get_snapshot(game_id)).splitlines()

        assert lines[1] == "Category 1-1: 400 600 800 1000"
        assert lines[2] == "Category 1-2: 200 400 600 800 1000"
        assert lines[-3:] == ["Alex                  0  <- picks next", "Bo                    0", "```"]

    def test_a_finished_category_and_the_final(self, execute):
        game_id = started_game(ALEX)
        execute(Database.TRIVIA, "UPDATE trivia_clues SET status = 'done' WHERE round = 1 AND category_position = 1")
        assert board_text(db.get_snapshot(game_id)).splitlines()[1] == "Category 1-1: -"

        skip_to(execute, Database.TRIVIA, game_id, 3)
        assert board_text(db.get_snapshot(game_id)).splitlines()[1] == "Final: The Final category"
