"""What the posts of a trivia night say: the clue players see, the host's panel and the final standings."""

from collections.abc import Sequence
from datetime import datetime

import discord

from db.trivia import Answer, Clue, ClueStatus, Player, Ruling, Snapshot, Standing
from utils.trivia import FINAL_ROUND, MAX_PLAYERS, wager_limit

FINAL_SECONDS = 45
PINK = discord.Color(0xff4980)
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}
NO_ANSWER = "(no answer)"


def _bold(name: str) -> str:
    return f"**{discord.utils.escape_markdown(name)}**"


def _names(players: Sequence[Player]) -> str:
    return ", ".join(discord.utils.escape_markdown(player.name) for player in players) or "nobody"


def _gap(answer: Answer, first: Answer) -> str:
    """How long after the first buzz this one came. The time is in the button press's ID, in milliseconds."""
    return f"+{((answer.press_id >> 22) - (first.press_id >> 22)) / 1000:.2f}s"


def _heading(clue: Clue) -> str:
    return f"Final: {clue.category}" if clue.is_final else f"{clue.category} for {clue.value}"


def _ruling_line(snapshot: Snapshot, answer: Answer) -> str:
    """How one player did: ✅ Alex +600."""
    mark = "✅" if answer.ruling is Ruling.RIGHT else "❌"
    said = f" said “{discord.utils.escape_markdown(answer.response or NO_ANSWER)}”" if snapshot.clue.is_final else ""
    points = f" {answer.points:+}" if answer.points else ""
    return f"{mark} {_bold(snapshot.name(answer.user_id))}{said}{points}"


# --- What players see --------------------------------------------------------------------------

def lobby_embed(title: str, players: Sequence[Player]) -> discord.Embed:
    """The post players join the game with."""
    lines = [f"Press **Join** to play. The host starts the game when everyone is in (up to {MAX_PLAYERS} players).", "",
             f"**Playing ({len(players)}):** {_names(players)}"]
    return discord.Embed(title=f"🎤 {title}", description="\n".join(lines), color=PINK)


def clue_embed(snapshot: Snapshot, answer_by: datetime | None = None) -> discord.Embed | None:
    """
    The current clue as players see it, or None while only the host may see it. answer_by is when the Final's
    countdown ends (it's only a guide: the host decides when to lock the answers).
    """
    clue = snapshot.clue
    if clue is None or clue.status is ClueStatus.HIDDEN:
        return None
    if clue.status is ClueStatus.WAGERING:
        return _wagering_embed(snapshot)
    if clue.status is ClueStatus.READING:
        if not clue.is_daily_double:
            return None
        wagered = f"{_bold(snapshot.name(clue.picked_by))} wagers **{snapshot.waiting[0].wager}**. Here comes the clue…"
        return discord.Embed(title=f"⭐ Daily Double! {_heading(clue)}", description=wagered, color=PINK)

    lines = [clue.clue, ""] + [_ruling_line(snapshot, answer) for answer in snapshot.ruled]
    if clue.status is ClueStatus.DONE:
        lines += [f"**Answer: {clue.answer}**"] if snapshot.ruled else ["Nobody got it.", f"**Answer: {clue.answer}**"]
    elif clue.status is ClueStatus.JUDGING:
        lines += _queue_lines(snapshot)
    elif clue.is_final:
        lines.append(f"⏳ Answer {discord.utils.format_dt(answer_by, 'R')}." if answer_by else "⏳ Send your answer.")
        lines.append("You can change it until the host locks the answers.")
    elif snapshot.ruled:
        lines.append("🔔 Buzzers are open again for everyone else!")
    return discord.Embed(title=_heading(clue), description="\n".join(lines), color=PINK)


def _wagering_embed(snapshot: Snapshot) -> discord.Embed:
    """Asks for wagers, before the clue is shown."""
    clue = snapshot.clue
    if clue.is_final:
        return discord.Embed(
            title=f"🏁 {_heading(clue)}", color=PINK,
            description="Everyone wagers in secret before seeing the clue: right adds your wager, wrong takes it away. "
                        "You need a wager to answer, and 0 is allowed.")
    limit = wager_limit(clue.round, snapshot.score(clue.picked_by))
    return discord.Embed(title=f"⭐ Daily Double! {_heading(clue)}", color=PINK,
                         description=f"{_bold(snapshot.name(clue.picked_by))} plays this one alone. "
                                     f"Wager up to **{limit}**.")


def _queue_lines(snapshot: Snapshot) -> list[str]:
    """Who is answering, and who is after them."""
    first, *others = snapshot.waiting
    name = _bold(snapshot.name(first.user_id))
    if snapshot.clue.is_final:
        return [f"📝 {name} said “{discord.utils.escape_markdown(first.response or NO_ANSWER)}”…"]
    if first.wager is not None:
        return [f"🎤 {name} is up, for **{first.wager}**."]
    lines = [f"🎤 {name} is up!"]
    if others:
        lines.append("Next: " + ", ".join(
            f"{discord.utils.escape_markdown(snapshot.name(answer.user_id))} ({_gap(answer, first)})"
            for answer in others))
    return lines


def standings_embed(title: str, standings: Sequence[Standing], hearts_awarded: bool) -> discord.Embed:
    """The final standings, with the hearts everyone earned if they were awarded."""
    lines = []
    for standing in standings:
        hearts = f" · +{standing.hearts} 💜" if hearts_awarded else ""
        lines.append(f"{MEDALS.get(standing.place, f'{standing.place}.')} {_bold(standing.name)}: "
                     f"{standing.score}{hearts}")
    return discord.Embed(title=f"🏆 {title}: final standings", description="\n".join(lines) or "Nobody played.",
                         color=discord.Color.gold())


def hearts_announcement(title: str, standings: Sequence[Standing]) -> str:
    """The post in #dispatch-news about the hearts everyone earned."""
    lines = [f"🎤 **{title}** is over! Hearts earned:"]
    lines += [f"{MEDALS.get(standing.place, '•')} <@{standing.user_id}>: {standing.hearts} hearts"
              for standing in standings]
    return "\n".join(lines)


# --- What the host sees ------------------------------------------------------------------------

def panel_embed(snapshot: Snapshot, category: int | None = None) -> discord.Embed:
    """The host's panel: what is happening, what to do next, and the clue with its answer."""
    if snapshot.game.picker_id is None:
        lines = [f"**Joined ({len(snapshot.players)}):** {_names(snapshot.players)}", "",
                 "Start when everyone is in. The first to pick is drawn at random. Latecomers can still join."]
    elif snapshot.in_progress:
        lines = _clue_lines(snapshot)
    elif snapshot.is_over:
        lines = ["That was the Final. Finish the game to post the standings. After that nothing can be undone."]
    elif snapshot.round == FINAL_ROUND:
        lines = ["Both boards are done. Open the Final when everyone is ready to wager."]
    else:
        lines = [f"**Round {snapshot.round}:** {_bold(snapshot.name(snapshot.game.picker_id))} picks."]
        if category is not None:
            chosen = next(clue.category for clue in snapshot.board if clue.category_position == category)
            lines.append(f"**{chosen}** for how much?")
    lines += ["", "**Scores:** " + (", ".join(f"{discord.utils.escape_markdown(player.name)} {player.score}"
                                              for player in snapshot.players) or "none yet")]
    embed = discord.Embed(title=f"🎛️ {snapshot.game.title}", description="\n".join(lines), color=PINK)
    embed.set_footer(text="Only you can see this. Keep it off the screen you share.")
    return embed


def _clue_lines(snapshot: Snapshot) -> list[str]:
    """The clue being played as the host sees it, and what happens next."""
    clue = snapshot.clue
    lines = [f"**{'⭐ Daily Double: ' if clue.is_daily_double else ''}{_heading(clue)}**",
             f"**Clue:** {clue.clue}", f"**Answer:** {clue.answer}"]
    if clue.media:
        lines.append(f"**Media:** {clue.media}")
    return lines + ["", *_next_step(snapshot)]


def _next_step(snapshot: Snapshot) -> list[str]:
    """What the host is waiting for, or should do now."""
    clue = snapshot.clue
    if clue.status is ClueStatus.READING:
        wager = f"{_bold(snapshot.name(clue.picked_by))} wagered **{snapshot.waiting[0].wager}**. " \
            if clue.is_daily_double else ""
        return [f"{wager}Read it out (and play any clip), then post it."]
    if clue.status is ClueStatus.JUDGING:
        return _queue_lines(snapshot)
    if clue.is_final:
        return _final_progress(snapshot)
    if clue.status is ClueStatus.WAGERING:
        return [f"Waiting for {_bold(snapshot.name(clue.picked_by))} to wager."]
    tried = [f"Already tried: {', '.join(snapshot.name(answer.user_id) for answer in snapshot.ruled)}."] \
        if snapshot.ruled else []
    return ["🔔 The buzzers are open.", *tried]


def _final_progress(snapshot: Snapshot) -> list[str]:
    """Who has wagered, or answered, in the Final and who the host is still waiting for."""
    if snapshot.clue.status is ClueStatus.WAGERING:
        done = {answer.user_id for answer in snapshot.answers}
        what, then = "wagered", "Post the clue once everyone has. Without a wager, a player can't answer."
    else:
        done = {answer.user_id for answer in snapshot.answers if answer.response}
        what, then = "answered", "Lock the answers when time is up. They can change them until then."
    waiting = [player for player in snapshot.players if player.user_id not in done]
    return [f"**{len(done)} of {len(snapshot.players)}** have {what}."
            + (f" Waiting for: {_names(waiting)}." if waiting else ""), then]
