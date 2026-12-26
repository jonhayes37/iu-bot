"""K-Potpourri: checks the picks a member sends, and fills the YouTube playlist from the saved ones."""

import asyncio
import logging
import re
from collections.abc import Collection
from dataclasses import dataclass, field

import discord

from db.potpourri import (
    PastUse, Pick, VideoStatus, get_event, get_past_uses, get_picks, get_playlist_videos, get_taken_videos,
    set_playlist_id, set_video_status, start_playlist
)
from services.youtube import (
    YT_REGEX, QuotaExceededError, YouTubeUnavailableError, add_video_to_playlist, create_playlist, get_video_snippets
)
from utils.potpourri import round_robin

logger = logging.getLogger('iu-bot')

# Per member, per playlist
MAX_PICKS = 25
# Long enough to recognise a video or a line by, short enough for 25 of them to fit in one message
SHOWN_LENGTH = 50


@dataclass
class CheckedPicks:
    """
    What a member sent, checked. With any problems nothing may be saved. repeats are only worth mentioning:
    videos played before, but not recently. looked_up is False if YouTube couldn't be asked about the videos.
    """
    picks: list[Pick] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    repeats: list[str] = field(default_factory=list)
    looked_up: bool = True


def video_url(video_id: str) -> str:
    """The short link to a video."""
    return f"https://youtu.be/{video_id}"


def shown_title(pick: Pick) -> str:
    """A pick's title (or its link if the title isn't known), short and safe to put in a message."""
    if not pick.title:
        return f"<{video_url(pick.video_id)}>"
    title = pick.title if len(pick.title) <= SHOWN_LENGTH else pick.title[:SHOWN_LENGTH - 1] + "…"
    return discord.utils.escape_markdown(title)


def _read_line(line: str) -> tuple[str | None, str | None]:
    """The video ID on a line, or what is wrong with the line: (video ID, None) or (None, problem)."""
    links = list(YT_REGEX.finditer(line))
    if len(links) > 1:
        return None, "has more than one link. Put each on its own line"
    # An ID is exactly 11 characters: a longer one was mistyped or two links ran together
    if not links or re.match(r"[\w-]", line[links[0].end():]):
        shown = line if len(line) <= SHOWN_LENGTH else line[:SHOWN_LENGTH - 1] + "…"
        return None, f"isn't a YouTube video link: `{shown.replace('`', '')}`"
    return links[0].group(1), None


async def _look_up(video_ids: list[str]) -> dict[str, dict] | None:
    """The videos' details from YouTube, or None if it can't be asked right now."""
    try:
        return await asyncio.to_thread(get_video_snippets, video_ids)
    except (QuotaExceededError, YouTubeUnavailableError) as ex:
        logger.warning("Couldn't look up K-Potpourri picks, so they are saved without checking they exist: %s", ex)
        return None


async def check_picks(number: int, user_id: int, text: str) -> CheckedPicks:
    """Reads a member's picks for a K-Potpourri, one YouTube link per line, and checks every one of them."""
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if len(lines) > MAX_PICKS:
        return CheckedPicks(problems=[f"You can send up to {MAX_PICKS} videos, but you have {len(lines)} lines."])

    read = [_read_line(line) for line in lines]
    video_ids = [video_id for video_id, _ in read if video_id]
    snippets = await _look_up(video_ids) if video_ids else {}

    # Nothing is awaited from here until the caller saves, so nobody can take one of these videos in between
    taken = get_taken_videos(number, user_id)
    uses = get_past_uses(number, video_ids)
    checked = CheckedPicks(looked_up=snippets is not None)
    first_line: dict[str, int] = {}
    for line_number, (video_id, problem) in enumerate(read, start=1):
        if video_id:
            snippet = (snippets or {}).get(video_id)
            pick = Pick(video_id, snippet["title"] if snippet else None)
            use = uses.get(video_id)
            if video_id in first_line:
                problem = f"is the same video as line {first_line[video_id]}"
            elif snippets is not None and snippet is None:
                problem = f"is a private or deleted video: {shown_title(pick)}"
            elif video_id in taken:
                problem = f"has already been picked by someone else this time: {shown_title(pick)}"
            elif use and use.recent:
                problem = f"was in K-Potpourri {use.number}, which is too recent to repeat: {shown_title(pick)}"
            elif use:
                checked.repeats.append(f"{shown_title(pick)} (K-Potpourri {use.number})")
            first_line.setdefault(video_id, line_number)
            checked.picks.append(pick)
        if problem:
            checked.problems.append(f"**Line {line_number}** {problem}")
    return checked


def close_picks(number: int, skipped: Collection[int]) -> list[tuple[int, Pick, PastUse]] | None:
    """
    Closes the picks and saves the playlist's order, without the members in `skipped`. Returns the picks left
    out because they were played recently: that is checked when they are sent, but another K-Potpourri's playlist
    may have been made since. Returns None, changing nothing, if there is nothing to play or it was already closed.
    """
    picks = {user_id: theirs for user_id, theirs in get_picks(number).items() if user_id not in skipped}
    uses = get_past_uses(number, [pick.video_id for theirs in picks.values() for pick in theirs])
    recent = {video_id: use for video_id, use in uses.items() if use.recent}

    playable = {user_id: [pick for pick in theirs if pick.video_id not in recent] for user_id, theirs in picks.items()}
    videos = round_robin({user_id: theirs for user_id, theirs in playable.items() if theirs})
    if not videos or not start_playlist(number, videos):
        return None
    return [(user_id, pick, recent[pick.video_id]) for user_id, theirs in picks.items() for pick in theirs
            if pick.video_id in recent]


async def fill_playlist(number: int, title: str) -> str | None:
    """
    Creates the YouTube playlist if there isn't one yet, and adds the videos still waiting. Returns None once
    every video has been tried, or why it stopped early; calling it again carries on from there.
    """
    try:
        playlist_id = get_event(number).playlist_id
        if not playlist_id:
            playlist_id = await asyncio.to_thread(create_playlist, title, "K-Potpourri Playlist")
            if not playlist_id:
                return "YouTube refused to create the playlist (the bot's logs say why)."
            set_playlist_id(number, playlist_id)

        for video in get_playlist_videos(number):
            if video.status is VideoStatus.PENDING:
                added = await asyncio.to_thread(add_video_to_playlist, playlist_id, video.video_id)
                set_video_status(number, video.position, VideoStatus.ADDED if added else VideoStatus.FAILED)
    except QuotaExceededError:
        return "The bot has used up today's YouTube allowance, which resets at midnight Pacific time."
    except YouTubeUnavailableError:
        return ("The bot can't reach YouTube right now. If it keeps happening, the bot's YouTube login may need "
                "renewing (the bot's logs say why).")
    return None
