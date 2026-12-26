"""Helpers for trivia tests: a small game file, a game in progress, and a server that remembers its posts."""

import itertools
from types import SimpleNamespace
from unittest import mock

import discord

from config import Channel
from db import trivia as db
from db.trivia import GameStatus, Ruling
from testsupport import fakes
from utils.trivia import FINAL_ROUND, ROUND_VALUES, read_game_file

HOST = 1
ALEX, BO, CAI = 101, 102, 103
NAMES = {HOST: "Host", ALEX: "Alex", BO: "Bo", CAI: "Cai"}

_press_ids = itertools.count(1)


def game_text(title: str = "Night 5", doubles: tuple[str, ...] = ("1-2-400", "2-1-800", "2-6-2000")) -> str:
    """A complete game file. Clue "Q1-2-400" is round 1, category 2 for 400. `doubles` are the Daily Doubles."""
    lines = [f"title: {title}"]
    for round_number, values in ROUND_VALUES.items():
        lines.append(f"== Round {round_number}")
        for category in range(1, 7):
            lines.append(f"# Category {round_number}-{category}")
            for value in values:
                key = f"{round_number}-{category}-{value}"
                lines.append(f"{value}{' *' if key in doubles else ''} | Q{key} | A{key}")
    return "\n".join(lines + ["== Final", "# The Final category", "Final question | Final answer"])


def press_id(milliseconds: int = 0) -> int:
    """A Discord ID made this many milliseconds after a fixed moment, like a button press's."""
    return ((10**12 + milliseconds) << 22) + next(_press_ids)


def started_game(*players: int, begin: bool = True) -> int:
    """Uploads and starts a game with these players, with the first one picking. Returns its ID."""
    db.save_game(read_game_file(game_text()))
    [game] = db.get_games(GameStatus.READY)
    db.start_game(game.game_id, HOST, 500)
    for user_id in players:
        db.join_game(game.game_id, user_id, NAMES.get(user_id, f"Player {user_id}"))
    if begin:
        with mock.patch("db.trivia.random.choice", return_value=players[0]):
            db.begin_first_board(game.game_id)
    return game.game_id


def clue_id(game_id: int, category: int, value: int) -> int:
    """The ID of a clue on the current board."""
    return next(clue.clue_id for clue in db.get_snapshot(game_id).board
                if (clue.category_position, clue.value) == (category, value))


def open_clue(game_id: int, category: int = 1, value: int = 200) -> int:
    """Picks and posts a clue, so the buzzers are open. Returns its ID."""
    clue = clue_id(game_id, category, value)
    assert db.pick_clue(clue) and db.post_clue(clue)
    return clue


def buzzed(clue: int, *players: int) -> None:
    """Has these players buzz, a tenth of a second apart, and locks the buzzers."""
    for position, user_id in enumerate(players):
        db.buzz(clue, user_id, press_id(position * 100))
    db.lock_answers(clue)


def skip_to(execute, database, game_id: int, round_number: int) -> None:
    """Marks every clue before a round as done."""
    execute(database, "UPDATE trivia_clues SET status = 'done' WHERE game_id = ? AND round < ?", game_id,
            round_number)


def opened_final(execute, database, game_id: int, wagers: dict[int, int]) -> int:
    """Skips to the Final, takes these wagers and posts the clue. Returns its ID."""
    skip_to(execute, database, game_id, FINAL_ROUND)
    clue = db.get_snapshot(game_id).board[0].clue_id
    assert db.pick_clue(clue)
    for user_id, amount in wagers.items():
        assert db.save_wager(clue, user_id, amount)
    assert db.post_clue(clue)
    return clue


def rule_all(game_id: int, *rulings: Ruling) -> None:
    """Rules on whoever is next, once for each ruling."""
    for ruling in rulings:
        snapshot = db.get_snapshot(game_id)
        assert db.rule(snapshot.clue.clue_id, snapshot.waiting[0].user_id, ruling)


def scores(game_id: int) -> dict[int, int]:
    """Everyone's score."""
    return {player.user_id: player.score for player in db.get_snapshot(game_id).players}


def http_error(kind: type[discord.HTTPException] = discord.NotFound) -> discord.HTTPException:
    """The error discord.py raises when a request is refused."""
    return kind(mock.Mock(status=404, reason="x"), "refused")


def remembering(channel: mock.MagicMock) -> mock.MagicMock:
    """
    Makes a channel keep its posts: `channel.posts` maps message IDs to what each one shows now (`embed`,
    `view`, `content`, `files`), in order. Editing a post that isn't there raises NotFound, like Discord.
    """
    channel.posts = {}

    async def send(content=None, **kwargs):
        message = mock.MagicMock(spec=discord.Message)
        message.id = fakes.next_id()
        channel.posts[message.id] = {"content": content, **kwargs}
        return message

    def partial(message_id):
        async def edit(**kwargs):
            if message_id not in channel.posts:
                raise http_error()
            if "attachments" in kwargs:
                kwargs["files"] = kwargs.pop("attachments")
            channel.posts[message_id].update(kwargs)

        async def delete():
            if channel.posts.pop(message_id, None) is None:
                raise http_error()
        return SimpleNamespace(edit=edit, delete=delete)

    channel.send = mock.AsyncMock(side_effect=send)
    channel.get_partial_message = mock.MagicMock(side_effect=partial)
    return channel


def make_server() -> SimpleNamespace:
    """
    A server with the event's thread and #dispatch-news, where the host can be DMed. `server.thread` and
    `server.dm` remember their posts, and `server.interaction(user_id)` is a press or command in the thread.
    """
    guild = fakes.make_guild(channels=(Channel.DISPATCH_NEWS,))
    client = fakes.make_client(guild=guild)
    thread = remembering(fakes.make_channel("Trivia Night 5", 500))
    thread.guild = guild
    client.get_channel = mock.MagicMock(side_effect=lambda channel_id: thread if channel_id == 500 else None)
    client.fetch_channel = mock.AsyncMock(return_value=thread)

    members = {user_id: fakes.make_member(user_id, name) for user_id, name in NAMES.items()}
    guild.members = list(members.values())
    for user_id, member in members.items():
        picture = mock.Mock(url=f"https://cdn.example/{user_id}.png", read=mock.AsyncMock(return_value=b"picture"))
        member.display_avatar.replace.return_value = picture
    dm = remembering(mock.MagicMock(spec=discord.DMChannel))
    members[HOST].dm_channel = None
    members[HOST].create_dm = mock.AsyncMock(return_value=dm)
    client.get_user.side_effect = members.get
    client.fetch_user.return_value = members[HOST]

    def interaction(user_id=HOST, press=None):
        made = fakes.make_interaction(user=members[user_id], channel=thread, guild=guild)
        made.client = client
        made.id = press or press_id()
        return made

    return SimpleNamespace(guild=guild, client=client, thread=thread, dm=dm, members=members,
                           news=guild.text_channels[0], interaction=interaction)


def only_post(channel: mock.MagicMock) -> dict:
    """What a channel's only post shows."""
    [post] = channel.posts.values()
    return post
