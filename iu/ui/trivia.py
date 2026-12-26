"""
Running a trivia night: the players' buttons, the host's panel, and the posts they change.

The database is the only record of the game. A button changes it through db/trivia.py, and then the posts are
drawn again from what it says, so a repeated press or a restart can't leave them disagreeing. Every button's ID
says which game or clue it is for, so old buttons keep working after a restart and can't act on a later clue.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from datetime import datetime, timedelta

import discord

from config import Channel
from db import trivia as db
from db.trivia import BuzzResult, Clue, ClueStatus, GameStatus, JoinResult, Ruling, Snapshot
from ui.base import SafeModal, report_interaction_error, reports_errors
from ui.trivia_board import board_image, board_text, profile_pictures, results_image
from ui.trivia_text import (
    FINAL_SECONDS, clue_embed, hearts_announcement, lobby_embed, panel_embed, standings_embed
)
from utils.trivia import FINAL_ROUND, MAX_PLAYERS, wager_limit, wager_minimum

logger = logging.getLogger('iu-bot')

# After the first buzz, how long to wait for others whose presses are still on their way
BUZZ_WINDOW_SECONDS = 1.0
# How long after the Final's countdown an answer sent in the last moment still counts
LATE_ANSWER_SECONDS = 2
# Short enough for all of them to fit in one post
MAX_FINAL_ANSWER_LENGTH = 100

_BUZZ_REPLIES = {
    BuzzResult.ALREADY_BUZZED: "You've already buzzed in on this clue.",
    BuzzResult.NOT_A_PLAYER: "You're not in this game. Press **Join** on the game's first post to play.",
    BuzzResult.CLOSED: "🔒 The buzzers are locked.",
}
_JOIN_REPLIES = {
    JoinResult.JOINED: "✅ You're in! Good luck.",
    JoinResult.ALREADY_IN: "You're already in this game.",
    JoinResult.FULL: f"❌ This game is full ({MAX_PLAYERS} players).",
    JoinResult.NOT_PLAYING: "❌ This game is over.",
}
# Buttons that go ahead are blue. "Wrong", a locked buzzer, and any that go back or undo something are grey
BUTTON_STYLE = discord.ButtonStyle.primary
GREY = discord.ButtonStyle.secondary
TOO_LATE = "🔒 It's too late for that now."
REDRAW_HINT = "The game itself is saved. Press the button again, or run `/trivia-panel` to redraw everything."

# Posts are drawn one at a time from the newest data, so a slow update can't overwrite a later one. The board
# has its own lock: making its image takes longest, and the clue and the panel shouldn't wait for it.
_post_lock = asyncio.Lock()
_board_lock = asyncio.Lock()
# Clues whose buzzers are about to lock, and the tasks doing it (asyncio needs them kept until they finish)
_closing: set[int] = set()
# When the Final's answers lock. It isn't saved: if the bot restarts, /trivia-panel starts the time again
_deadlines: dict[int, datetime] = {}
_tasks: set[asyncio.Task] = set()


# --- Drawing the posts -------------------------------------------------------------------------

async def _each(*steps: Awaitable):
    """Runs every step in order even if one fails, so one refused post doesn't hold up the rest. Then raises it."""
    failed = None
    for step in steps:
        try:
            await step
        except discord.HTTPException as ex:
            failed = failed or ex
    if failed:
        raise failed


async def _thread(client: discord.Client, snapshot: Snapshot) -> discord.abc.Messageable:
    """Where the game is being played."""
    thread_id = snapshot.game.thread_id
    return client.get_channel(thread_id) or await client.fetch_channel(thread_id)


async def _delete(channel: discord.abc.Messageable, message_id: int | None):
    """Removes one of the game's posts, if it is still there."""
    if message_id is None:
        return
    try:
        await channel.get_partial_message(message_id).delete()
    except discord.HTTPException as ex:
        logger.warning("Trivia: could not delete the post %s: %s", message_id, ex)


async def _show(channel: discord.abc.Messageable, message_id: int | None, remember: Callable[[int], None],
                embed: discord.Embed, view: discord.ui.View | None):
    """Updates a post, or sends it (and remembers it) if there isn't one yet or it was deleted."""
    if message_id is not None:
        try:
            await channel.get_partial_message(message_id).edit(embed=embed, view=view)
            return
        except discord.NotFound:
            logger.info("Trivia: the post %s is gone, so it is sent again.", message_id)
    message = await channel.send(embed=embed, **({"view": view} if view else {}))
    remember(message.id)


async def show_clue(client: discord.Client, game_id: int):
    """Brings the post with the current clue up to date. While only the host may see the clue, there is none."""
    async with _post_lock:
        snapshot = db.get_snapshot(game_id)
        message_id = snapshot.game.clue_message_id
        embed = clue_embed(snapshot, _deadlines.get(snapshot.game.current_clue_id))
        thread = await _thread(client, snapshot)
        if embed is None:
            if message_id is not None:          # the clue was picked by mistake and put back
                await _delete(thread, message_id)
                db.set_clue_message(game_id, None)
            return
        await _show(thread, message_id, lambda new_id: db.set_clue_message(game_id, new_id), embed,
                    clue_view(snapshot))


async def show_panel(client: discord.Client, game_id: int, category: int | None = None, resend: bool = False):
    """Brings the host's panel up to date, or sends a new one. `category` is the one the host is choosing from."""
    async with _post_lock:
        snapshot = db.get_snapshot(game_id)
        if snapshot.game.status is not GameStatus.PLAYING:
            return          # it ended while this was waiting, and the panel shows the final standings
        host = client.get_user(snapshot.game.host_id) or await client.fetch_user(snapshot.game.host_id)
        channel = host.dm_channel or await host.create_dm()
        message_id = snapshot.game.panel_message_id
        if resend:
            await _delete(channel, message_id)
            message_id = None
        await _show(channel, message_id, lambda new_id: db.set_panel_message(game_id, new_id),
                    panel_embed(snapshot, category), panel_view(snapshot, category))


async def _update_host(client: discord.Client, game_id: int):
    """Updates the panel after something a player did. If that fails, it isn't the player's problem."""
    try:
        await show_panel(client, game_id)
    except discord.HTTPException as ex:
        logger.warning("Trivia: could not update the host's panel: %s", ex)


async def show_board(client: discord.Client, game_id: int, repost: bool = False):
    """Updates the board where it is, or (repost) replaces it with a new one at the bottom of the thread."""
    async with _board_lock:
        snapshot = db.get_snapshot(game_id)
        thread = await _thread(client, snapshot)
        image = await board_image(snapshot, await profile_pictures(
            thread.guild, [player.user_id for player in snapshot.players]))
        text = None if image else board_text(snapshot)
        files = [discord.File(image, filename="board.png")] if image else []
        old_id = snapshot.game.board_message_id
        if old_id is not None and not repost:
            try:
                await thread.get_partial_message(old_id).edit(content=text, attachments=files)
                return
            except discord.NotFound:
                logger.info("Trivia: the board was deleted, so it is posted again.")
                for file in files:
                    file.reset()
        message = await thread.send(content=text, files=files)
        db.set_board_message(game_id, message.id)
        await _delete(thread, old_id)


async def show_everything(client: discord.Client, game_id: int):
    """Draws a game again from the database, with a new panel: after a restart, or if something went missing."""
    snapshot = db.get_snapshot(game_id)
    if snapshot.clue and not snapshot.clue.is_final and snapshot.clue.clue_id not in _closing:
        db.lock_answers(snapshot.clue.clue_id)      # someone buzzed just before a restart
    await show_panel(client, game_id, resend=True)
    if snapshot.game.picker_id is not None:
        _start_final_timer(client, game_id)
        await show_clue(client, game_id)
        await show_board(client, game_id)


# --- Joining and buzzing -----------------------------------------------------------------------

class TriviaJoinButton(discord.ui.DynamicItem[discord.ui.Button], template=r"trivia_join:(?P<game_id>\d+)"):
    """Joins the game. It works until the game ends, so latecomers can play too."""

    def __init__(self, game_id: int):
        super().__init__(discord.ui.Button(label="Join", emoji="🎤", style=BUTTON_STYLE,
                                           custom_id=f"trivia_join:{game_id}"))
        self.game_id = game_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item, match, /):
        return cls(int(match["game_id"]))

    @reports_errors
    async def callback(self, interaction: discord.Interaction):
        result = db.join_game(self.game_id, interaction.user.id, interaction.user.display_name)
        if result is not JoinResult.JOINED:
            await interaction.response.send_message(_JOIN_REPLIES[result], ephemeral=True)
            return
        snapshot = db.get_snapshot(self.game_id)
        await interaction.response.edit_message(embed=lobby_embed(snapshot.game.title, snapshot.players))
        await interaction.followup.send(_JOIN_REPLIES[result], ephemeral=True)
        await _update_host(interaction.client, self.game_id)
        if snapshot.game.picker_id is not None:
            await show_board(interaction.client, self.game_id)


def lobby_view(game_id: int) -> discord.ui.View:
    """The button under the game's first post."""
    view = discord.ui.View(timeout=None)
    view.add_item(TriviaJoinButton(game_id))
    return view


class TriviaBuzzButton(discord.ui.DynamicItem[discord.ui.Button], template=r"trivia_buzz:(?P<clue_id>\d+)"):
    """The buzzer."""

    def __init__(self, clue_id: int, locked: bool = False):
        super().__init__(discord.ui.Button(
            label="Locked" if locked else "BUZZ", emoji="🔔", disabled=locked, custom_id=f"trivia_buzz:{clue_id}",
            style=GREY if locked else BUTTON_STYLE))
        self.clue_id = clue_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item, match, /):
        return cls(int(match["clue_id"]))

    @reports_errors
    async def callback(self, interaction: discord.Interaction):
        # The interaction's ID holds the moment Discord received the press, so a slow bot can't change the order
        result = db.buzz(self.clue_id, interaction.user.id, interaction.id)
        if result is not BuzzResult.BUZZED:
            await interaction.response.send_message(_BUZZ_REPLIES[result], ephemeral=True)
            return
        if self.clue_id not in _closing:
            _closing.add(self.clue_id)
            _run_later(_lock_buzzers(interaction.client, self.clue_id))
        await interaction.response.defer()


def _run_later(work: Coroutine):
    """Runs something in the background."""
    task = asyncio.create_task(work)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _lock_buzzers(client: discord.Client, clue_id: int):
    """Gives everyone's presses a moment to arrive, then locks the buzzers and shows who is up."""
    await asyncio.sleep(BUZZ_WINDOW_SECONDS)
    _closing.discard(clue_id)       # before drawing: the host may reopen the buzzers while that is going on
    await _lock_and_show(client, clue_id)


def _start_final_timer(client: discord.Client, game_id: int):
    """Starts the countdown if the Final's answers are open and it isn't running yet."""
    snapshot = db.get_snapshot(game_id)
    clue = snapshot.clue
    if clue is None or not clue.is_final or clue.status is not ClueStatus.OPEN or clue.clue_id in _deadlines:
        return
    _deadlines[clue.clue_id] = deadline = discord.utils.utcnow() + timedelta(seconds=FINAL_SECONDS)
    _run_later(_lock_final(client, clue.clue_id, deadline))


async def _lock_final(client: discord.Client, clue_id: int, deadline: datetime):
    """Locks the Final's answers when time is up, unless the host already did."""
    await asyncio.sleep(FINAL_SECONDS + LATE_ANSWER_SECONDS)
    if _deadlines.get(clue_id) is deadline:         # otherwise it was locked, and maybe reopened with more time
        del _deadlines[clue_id]
        await _lock_and_show(client, clue_id)


async def _lock_and_show(client: discord.Client, clue_id: int):
    """Stops new answers to a clue and shows who is up."""
    try:
        db.lock_answers(clue_id)
        game = db.get_playing_game()
        if game is not None:
            await asyncio.gather(show_clue(client, game.game_id), show_panel(client, game.game_id))
    except Exception:
        logger.exception("Trivia: could not show who is up on clue %s. /trivia-panel draws it again.", clue_id)


# --- Wagers and the Final's answers ------------------------------------------------------------

class WagerModal(SafeModal):
    """Asks a player how much to wager."""

    def __init__(self, clue: Clue, score: int):
        super().__init__(title="Your wager")
        self.clue = clue
        self.least = wager_minimum(score)
        self.most = wager_limit(clue.round, score)
        self.amount = discord.ui.TextInput(max_length=7, placeholder=str(self.least))
        self.add_item(discord.ui.Label(text=f"How much will you wager? ({self.least} to {self.most})",
                                       component=self.amount))

    # pylint: disable=arguments-differ
    async def on_submit(self, interaction: discord.Interaction):
        typed = self.amount.value.strip().replace(",", "")
        if not typed.isdecimal() or not self.least <= int(typed) <= self.most:
            await interaction.response.send_message(f"❌ You must wager between {self.least} and {self.most}! "
                                                    "Press the button to try again.", ephemeral=True)
            return
        if not db.save_wager(self.clue.clue_id, interaction.user.id, int(typed)):
            await interaction.response.send_message(TOO_LATE, ephemeral=True)
            return
        await interaction.response.send_message(f"✅ You wagered **{int(typed)}**.", ephemeral=True)
        await _update_host(interaction.client, self.clue.game_id)
        if self.clue.is_daily_double:
            await show_clue(interaction.client, self.clue.game_id)      # everyone hears the clue is coming


class TriviaWagerButton(discord.ui.DynamicItem[discord.ui.Button], template=r"trivia_wager:(?P<clue_id>\d+)"):
    """Opens the wager form, for a Daily Double's picker or for everyone in the Final."""

    def __init__(self, clue_id: int):
        super().__init__(discord.ui.Button(label="Wager", emoji="💰", style=BUTTON_STYLE,
                                           custom_id=f"trivia_wager:{clue_id}"))
        self.clue_id = clue_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item, match, /):
        return cls(int(match["clue_id"]))

    @reports_errors
    async def callback(self, interaction: discord.Interaction):
        snapshot = _snapshot_of(self.clue_id, ClueStatus.WAGERING)
        user_id = interaction.user.id
        if snapshot is None:
            text = TOO_LATE
        elif user_id not in {player.user_id for player in snapshot.players}:
            text = _BUZZ_REPLIES[BuzzResult.NOT_A_PLAYER]
        elif not snapshot.clue.is_final and user_id != snapshot.clue.picked_by:
            text = f"Only {snapshot.name(snapshot.clue.picked_by)} plays this Daily Double."
        else:
            await interaction.response.send_modal(WagerModal(snapshot.clue, snapshot.score(user_id)))
            return
        await interaction.response.send_message(text, ephemeral=True)


class FinalAnswerModal(SafeModal):
    """Takes a player's answer to the Final."""

    def __init__(self, clue: Clue, earlier: str | None):
        super().__init__(title="Your final answer")
        self.clue = clue
        self.answer = discord.ui.TextInput(max_length=MAX_FINAL_ANSWER_LENGTH, default=earlier)
        self.add_item(discord.ui.Label(text="Your answer", component=self.answer))

    # pylint: disable=arguments-differ
    async def on_submit(self, interaction: discord.Interaction):
        answer = " ".join(self.answer.value.split())
        if not db.save_response(self.clue.clue_id, interaction.user.id, answer):
            await interaction.response.send_message(TOO_LATE, ephemeral=True)
            return
        await interaction.response.send_message(
            f"✅ Your answer is **{discord.utils.escape_markdown(answer)}**. Press the button again to change it.",
            ephemeral=True)
        await _update_host(interaction.client, self.clue.game_id)

    # pylint: disable=arguments-differ
    async def on_error(self, interaction: discord.Interaction, error: Exception):
        await report_interaction_error(interaction, error, keep_text={"your_answer.txt": self.answer.value})


class TriviaAnswerButton(discord.ui.DynamicItem[discord.ui.Button], template=r"trivia_answer:(?P<clue_id>\d+)"):
    """Opens the form for the Final's answer."""

    def __init__(self, clue_id: int):
        super().__init__(discord.ui.Button(label="Answer", emoji="📝", style=BUTTON_STYLE,
                                           custom_id=f"trivia_answer:{clue_id}"))
        self.clue_id = clue_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item, match, /):
        return cls(int(match["clue_id"]))

    @reports_errors
    async def callback(self, interaction: discord.Interaction):
        snapshot = _snapshot_of(self.clue_id, ClueStatus.OPEN)
        if snapshot is None:
            await interaction.response.send_message(TOO_LATE, ephemeral=True)
            return
        mine = next((answer for answer in snapshot.answers if answer.user_id == interaction.user.id), None)
        if mine is None:
            await interaction.response.send_message("❌ Only players who wagered can answer the Final.", ephemeral=True)
            return
        await interaction.response.send_modal(FinalAnswerModal(snapshot.clue, mine.response))


def _snapshot_of(clue_id: int, status: ClueStatus) -> Snapshot | None:
    """The game being played, if this is its current clue and the clue has this status."""
    game = db.get_playing_game()
    if game is None or game.current_clue_id != clue_id:
        return None
    snapshot = db.get_snapshot(game.game_id)
    return snapshot if snapshot.clue.status is status else None


def clue_view(snapshot: Snapshot) -> discord.ui.View | None:
    """The button under the clue: a wager, the buzzer or the Final's answer."""
    clue = snapshot.clue
    button = None
    if clue.status is ClueStatus.WAGERING:
        button = TriviaWagerButton(clue.clue_id)
    elif clue.status is ClueStatus.OPEN:
        button = TriviaAnswerButton(clue.clue_id) if clue.is_final else TriviaBuzzButton(clue.clue_id)
    elif clue.status is ClueStatus.JUDGING and not clue.is_final and not clue.is_daily_double:
        button = TriviaBuzzButton(clue.clue_id, locked=True)
    if button is None:
        return None
    view = discord.ui.View(timeout=None)
    view.add_item(button)
    return view


# --- The host's panel --------------------------------------------------------------------------

class TriviaHostButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"trivia_host:(?P<action>[a-z]+):(?P<game_id>\d+):(?P<target>\d+):(?P<user_id>\d+)"):
    """
    One button of the host's panel. `target` is the clue it acts on (or the category being chosen) and `user_id`
    the player being ruled on, so pressing an old one, or the same one twice, changes nothing.
    """

    def __init__(self, action: str, game_id: int, target: int = 0, user_id: int = 0, **look):
        super().__init__(discord.ui.Button(
            custom_id=f"trivia_host:{action}:{game_id}:{target}:{user_id}", **{"style": BUTTON_STYLE} | look))
        self.action = action
        self.game_id = game_id
        self.target = target
        self.user_id = user_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item, match, /):
        return cls(match["action"], int(match["game_id"]), int(match["target"]), int(match["user_id"]))

    @reports_errors
    async def callback(self, interaction: discord.Interaction):
        game = db.get_playing_game()
        if game is None or game.game_id != self.game_id or game.host_id != interaction.user.id:
            await interaction.response.send_message("❌ You're not hosting this game any more, or it is over.",
                                                    ephemeral=True)
            return
        await interaction.response.defer()
        try:
            await getattr(self, f"_on_{self.action}")(interaction.client)
        except discord.HTTPException as ex:
            await report_interaction_error(interaction, ex, next_step=REDRAW_HINT)

    async def _draw(self, client: discord.Client, changed: bool, *, board: bool = False, repost: bool = False):
        """
        Draws the clue and the panel, and the board if this step changed it. The first two are drawn even if
        nothing changed, so pressing a button again repairs a post that Discord refused the first time.
        """
        _start_final_timer(client, self.game_id)
        steps = [show_clue(client, self.game_id), show_panel(client, self.game_id)]
        if changed and (board or repost):
            steps.append(show_board(client, self.game_id, repost))
        await _each(*steps)

    def _in_final(self) -> bool:
        """Whether the Final has been opened. Its image is left alone from then until the results."""
        clue = db.get_snapshot(self.game_id).clue
        return clue is not None and clue.is_final

    async def _on_start(self, client: discord.Client):
        await self._draw(client, db.begin_first_board(self.game_id), repost=True)

    async def _on_category(self, client: discord.Client):
        snapshot = db.get_snapshot(self.game_id)
        still_choosing = not snapshot.in_progress and snapshot.round != FINAL_ROUND
        await show_panel(client, self.game_id, self.target if self.target and still_choosing else None)

    async def _on_pick(self, client: discord.Client):
        picked = db.pick_clue(self.target)
        await self._draw(client, picked, board=not self._in_final())

    async def _on_post(self, client: discord.Client):
        await self._draw(client, db.post_clue(self.target))

    async def _on_lock(self, client: discord.Client):
        _deadlines.pop(self.target, None)
        await self._draw(client, db.lock_answers(self.target))

    async def _on_right(self, client: discord.Client):
        await self._rule(client, Ruling.RIGHT)

    async def _on_wrong(self, client: discord.Client):
        await self._rule(client, Ruling.WRONG)

    async def _rule(self, client: discord.Client, ruling: Ruling):
        ruled = db.rule(self.target, self.user_id, ruling)
        done = not db.get_snapshot(self.game_id).in_progress
        await self._draw(client, ruled, repost=done and not self._in_final())

    async def _on_nobody(self, client: discord.Client):
        closed = db.close_unanswered(self.target)
        if not closed and self.target not in _closing:
            db.lock_answers(self.target)        # someone had buzzed just before a restart, so they are up
        await self._draw(client, closed, repost=True)

    async def _on_undo(self, client: discord.Client):
        await self._draw(client, db.undo(self.target), board=not self._in_final())

    async def _on_finish(self, client: discord.Client):
        # target is 1 to award hearts
        await finish(client, self.game_id, award_hearts=bool(self.target))


async def finish(client: discord.Client, game_id: int, award_hearts: bool) -> bool:
    """Ends the game, pays the hearts and posts the final standings. False if it had already ended."""
    standings = db.finish_game(game_id, award_hearts)
    if standings is None:
        return False
    snapshot = db.get_snapshot(game_id)
    title = snapshot.game.title
    thread = await _thread(client, snapshot)
    embed = standings_embed(title, standings, award_hearts)
    image = await results_image(title, standings, award_hearts, await profile_pictures(
        thread.guild, [standing.user_id for standing in standings])) if standings else None
    results = {"file": discord.File(image, filename="results.png")} if image else {"embed": embed}
    steps = [thread.send(**results), show_finished_panel(client, snapshot, embed)]
    if award_hearts and standings:
        steps.append(_announce_hearts(thread.guild, hearts_announcement(title, standings)))
    await _each(*steps)
    return True


async def show_finished_panel(client: discord.Client, snapshot: Snapshot, embed: discord.Embed):
    """Replaces the host's panel with the final standings, so its buttons are gone."""
    if snapshot.game.panel_message_id is None:
        return
    try:
        async with _post_lock:
            host = client.get_user(snapshot.game.host_id) or await client.fetch_user(snapshot.game.host_id)
            channel = host.dm_channel or await host.create_dm()
            await channel.get_partial_message(snapshot.game.panel_message_id).edit(embed=embed, view=None)
    except discord.HTTPException as ex:
        logger.warning("Trivia: could not close the host's panel: %s", ex)


async def _announce_hearts(guild: discord.Guild, text: str):
    """Tells #dispatch-news who earned hearts. They are already paid, so a failure is only logged."""
    channel = discord.utils.get(guild.text_channels, name=Channel.DISPATCH_NEWS)
    if channel is None:
        logger.warning("Trivia: there is no #%s to announce the hearts in.", Channel.DISPATCH_NEWS)
        return
    try:
        await channel.send(text)
    except discord.HTTPException as ex:
        logger.warning("Trivia: could not announce the hearts: %s", ex)


def panel_view(snapshot: Snapshot, category: int | None = None) -> discord.ui.View:
    """The buttons the host can use right now."""
    view = discord.ui.View(timeout=None)
    for button in _panel_buttons(snapshot, category):
        view.add_item(button)
    return view


def _panel_buttons(snapshot: Snapshot, category: int | None) -> list[TriviaHostButton]:
    game_id, clue = snapshot.game.game_id, snapshot.clue
    if snapshot.game.picker_id is None:
        return [TriviaHostButton("start", game_id, label="Start the game",
                                 disabled=not snapshot.players)]
    if snapshot.in_progress:
        return _clue_buttons(snapshot)

    if snapshot.is_over:
        buttons = [TriviaHostButton("finish", game_id, 1, label="Finish and award hearts"),
                   TriviaHostButton("finish", game_id, 0, label="Finish without hearts")]
    elif snapshot.round == FINAL_ROUND:
        buttons = [TriviaHostButton("pick", game_id, snapshot.board[0].clue_id, label="Open the Final")]
    elif category is not None:
        buttons = [TriviaHostButton("pick", game_id, option.clue_id, label=str(option.value),
                                    disabled=option.status is not ClueStatus.HIDDEN)
                   for option in snapshot.board if option.category_position == category]
        return buttons + [TriviaHostButton("category", game_id, label="Back", style=GREY)]
    else:
        left = {option.category_position for option in snapshot.board if option.status is ClueStatus.HIDDEN}
        buttons = [TriviaHostButton("category", game_id, option.category_position, label=option.category,
                                    disabled=option.category_position not in left)
                   for option in {clue.category_position: clue for clue in snapshot.board}.values()]
    if clue is not None:
        buttons.append(TriviaHostButton("undo", game_id, clue.clue_id, label="Undo the last ruling", style=GREY))
    return buttons


def _clue_buttons(snapshot: Snapshot) -> list[TriviaHostButton]:
    """The buttons while a clue is being played."""
    game_id, clue = snapshot.game.game_id, snapshot.clue
    put_back = TriviaHostButton("undo", game_id, clue.clue_id, label="Put it back", style=GREY)
    undo = TriviaHostButton("undo", game_id, clue.clue_id, label="Undo", style=GREY)
    post = TriviaHostButton("post", game_id, clue.clue_id, label="Post clue",
                            disabled=clue.is_final and not snapshot.answers)
    if clue.status is ClueStatus.WAGERING:
        return [post] if clue.is_final else [put_back]
    if clue.status is ClueStatus.READING:
        return [post, put_back]
    if clue.status is ClueStatus.OPEN:
        ending = TriviaHostButton("lock", game_id, clue.clue_id, label="Lock answers") if clue.is_final \
            else TriviaHostButton("nobody", game_id, clue.clue_id, label="Nobody got it")
        return [ending] + ([undo] if snapshot.ruled else [])
    player = snapshot.waiting[0].user_id
    ruling = [TriviaHostButton("right", game_id, clue.clue_id, player, label="Right", emoji="✅"),
              TriviaHostButton("wrong", game_id, clue.clue_id, player, label="Wrong", emoji="❌", style=GREY)]
    return ruling + ([undo] if snapshot.ruled or clue.is_final else [])
