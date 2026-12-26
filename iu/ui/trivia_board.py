"""The trivia board and the final results as images (or the board as text, if its image can't be made)."""

import asyncio
import base64
import io
import itertools
import logging
from collections.abc import Sequence
from pathlib import Path

import discord
from jinja2 import Environment, FileSystemLoader

from db.trivia import Clue, ClueStatus, Snapshot, Standing
from ui import bracket_renderer
from utils.trivia import CATEGORIES_PER_BOARD, FINAL_ROUND, NewClue

WIDTH = 1500
CLUES_HEIGHT = 906          # the board and the space around it
SCORE_ROW_HEIGHT = 96
SCORE_GAP = 14
SCORES_MARGIN = 22          # between the board and the scores
SCORES_PER_ROW = 4
RESULTS_HEIGHT = 1000
NAME_WIDTH = 16             # in the text version

PICTURE_SIZE = 128
PICTURE_SECONDS = 3         # how long to wait for a profile picture before drawing without it

logger = logging.getLogger('iu-bot')

# Profile pictures by their address, which changes when someone picks a new one
_pictures: dict[str, str] = {}

# autoescape: category and player names end up in a page Chromium opens
_templates = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True)


async def profile_pictures(guild: discord.Guild, user_ids: Sequence[int]) -> dict[int, str]:
    """The profile pictures of these members as data URLs. Anyone whose picture can't be loaded is left out."""
    pictures = await asyncio.gather(*(_picture(guild.get_member(user_id)) for user_id in user_ids))
    return {user_id: picture for user_id, picture in zip(user_ids, pictures) if picture}


async def _picture(member: discord.Member | None) -> str | None:
    if member is None:
        return None
    asset = member.display_avatar.replace(size=PICTURE_SIZE, format="png")
    if asset.url not in _pictures:
        try:
            data = await asyncio.wait_for(asset.read(), PICTURE_SECONDS)
        except Exception as ex:             # a picture is only decoration, so it never holds up the game
            logger.warning("Trivia: could not load the profile picture of %s: %r", member.id, ex)
            return None
        _pictures[asset.url] = f"data:image/png;base64,{base64.b64encode(data).decode()}"
    return _pictures[asset.url]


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
        width=WIDTH, height=height, players=players, per_row=min(max(len(players), SCORES_PER_ROW - 1), SCORES_PER_ROW),
        final_category=clues[0].category if is_final else None,
        categories=[clue.category for clue in clues[:CATEGORIES_PER_BOARD]],
        rows=[[{"value": clue.value, "state": _state(clue)} for clue in row]
              for row in itertools.batched(clues, CATEGORIES_PER_BOARD)])
    return await bracket_renderer.render_html_to_image(html, WIDTH, height, wait_until="load")


async def board_image(snapshot: Snapshot, pictures: dict[int, str]) -> io.BytesIO | None:
    """The board as it is now, with the scores under it, or None if it can't be drawn."""
    return await _render(snapshot.board, [
        {"name": player.name, "score": player.score, "picture": pictures.get(player.user_id),
         "is_picker": player.user_id == snapshot.game.picker_id}
        for player in snapshot.players])


async def results_image(title: str, standings: Sequence[Standing], hearts_awarded: bool,
                        pictures: dict[int, str]) -> io.BytesIO | None:
    """Everyone on a podium, from first place on the left to last on the right."""
    columns = [{"name": standing.name, "score": standing.score, "place": standing.place,
                "hearts": standing.hearts if hearts_awarded else None, "picture": pictures.get(standing.user_id)}
               for standing in standings]
    html = _templates.get_template("trivia_results.html.j2").render(
        width=WIDTH, height=RESULTS_HEIGHT, title=title, columns=columns)
    return await bracket_renderer.render_html_to_image(html, WIDTH, RESULTS_HEIGHT, wait_until="load")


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
