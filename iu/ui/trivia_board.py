"""The trivia board as an image (or as text, if the image can't be made)."""

import io
import itertools
from collections.abc import Sequence
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from db.trivia import Clue, ClueStatus, Snapshot
from ui import bracket_renderer
from utils.trivia import CATEGORIES_PER_BOARD, FINAL_ROUND, NewClue

WIDTH = 1500
CLUES_HEIGHT = 906          # the board and the space around it
SCORE_ROW_HEIGHT = 72
SCORE_GAP = 14
SCORES_MARGIN = 22          # between the board and the scores
SCORES_PER_ROW = 4
NAME_WIDTH = 16             # in the text version

# autoescape: category and player names end up in a page Chromium opens
_templates = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True)


def _height(player_count: int) -> int:
    """The height of the image, which grows by a row for every four players."""
    if not player_count:
        return CLUES_HEIGHT
    rows = -(-player_count // SCORES_PER_ROW)
    return CLUES_HEIGHT + SCORES_MARGIN + rows * SCORE_ROW_HEIGHT + (rows - 1) * SCORE_GAP


def _state(clue: Clue | NewClue) -> str:
    """How a clue looks on the board: "done", "live" (being played) or "" (not picked yet)."""
    status = getattr(clue, "status", ClueStatus.HIDDEN)
    return {ClueStatus.HIDDEN: "", ClueStatus.DONE: "done"}.get(status, "live")


async def _render(clues: Sequence[Clue | NewClue], players: list[dict]) -> io.BytesIO | None:
    """Draws one round. `clues` go across the board, one row of values at a time."""
    is_final = clues[0].round == FINAL_ROUND
    height = _height(len(players))
    html = _templates.get_template("trivia_board.html.j2").render(
        width=WIDTH, height=height, players=players, per_row=max(1, min(len(players), SCORES_PER_ROW)),
        final_category=clues[0].category if is_final else None,
        categories=[clue.category for clue in clues[:CATEGORIES_PER_BOARD]],
        rows=[[{"value": clue.value, "state": _state(clue)} for clue in row]
              for row in itertools.batched(clues, CATEGORIES_PER_BOARD)])
    return await bracket_renderer.render_html_to_image(html, WIDTH, height, wait_until="load")


async def board_image(snapshot: Snapshot) -> io.BytesIO | None:
    """The board as it is now, with the scores under it, or None if it can't be drawn."""
    return await _render(snapshot.board, [
        {"name": player.name, "score": player.score, "is_picker": player.user_id == snapshot.game.picker_id}
        for player in snapshot.players])


async def preview_image(clues: Sequence[NewClue], round_number: int) -> io.BytesIO | None:
    """One round of an uploaded game as it will look when it starts."""
    board = sorted((clue for clue in clues if clue.round == round_number),
                   key=lambda clue: (clue.value, clue.category_position))
    return await _render(board, [])


def board_text(snapshot: Snapshot) -> str:
    """The board in words, so a game can carry on when the image can't be made."""
    if snapshot.round == FINAL_ROUND:
        lines = [f"Final: {snapshot.board[0].category}"]
    else:
        lines = []
        for position in range(1, CATEGORIES_PER_BOARD + 1):
            column = [clue for clue in snapshot.board if clue.category_position == position]
            left = [str(clue.value) for clue in column if clue.status is ClueStatus.HIDDEN]
            lines.append(f"{column[0].category}: {' '.join(left) or '-'}")
    lines.append("")
    lines += [f"{player.name[:NAME_WIDTH]:<{NAME_WIDTH}} {player.score:>6}"
              f"{'  <- picks next' if player.user_id == snapshot.game.picker_id else ''}"
              for player in snapshot.players]
    return "```\n" + "\n".join(lines).replace("`", "'") + "\n```"
