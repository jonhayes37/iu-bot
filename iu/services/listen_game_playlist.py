"""Adds a listen game submission to the round's YouTube playlist, creating the playlist if needed."""

import asyncio
import enum
import logging
from typing import NamedTuple

import discord

from db.listen_game import Round, update_round_playlist_db
from services.youtube import (
    QuotaExceededError, YouTubeUnavailableError, add_video_to_playlist, create_listen_game_playlist,
    remove_video_from_playlist
)

logger = logging.getLogger('iu-bot')

# The YouTube calls run in worker threads so they don't freeze the bot, which means other commands
# can run while one is waiting. Only one submission is processed at a time so that the "already
# claimed" check, the playlist update and the save can't interleave between two players.
SUBMISSION_LOCK = asyncio.Lock()


class PlaylistOutcome(enum.Enum):
    """What happened when a song was put into the round's playlist."""
    ADDED = "added"
    QUOTA_EXCEEDED = "quota_exceeded"
    CREATE_FAILED = "create_failed"
    ADD_FAILED = "add_failed"
    YOUTUBE_UNAVAILABLE = "youtube_unavailable"


class PlaylistResult(NamedTuple):
    """
    The outcome, the round's playlist ID (None only if the playlist could not be created), and whether the
    song being replaced is still in the playlist although the new one should be saved.
    """
    outcome: PlaylistOutcome
    playlist_id: str | None
    old_song_left: bool = False


def old_song_left_note(title: str) -> str:
    """Tells the GM that a replaced song has to be taken out of the playlist by hand."""
    return (f"\n\n⚠️ The song it replaced (`{title}`) couldn't be taken out of the round's YouTube playlist, so "
            "remove it there by hand.")


def get_host_name(guild: discord.Guild, host_id: int) -> str:
    """The listener's display name, for naming the round's playlist. Call this on the event loop."""
    host_member = guild.get_member(host_id)
    return host_member.display_name if host_member else "Unknown"


def put_song_in_round_playlist(
    host_name: str, active_round: Round, video_id: str, previous_video_id: str | None = None
) -> PlaylistResult:
    """
    Adds video_id to the round's playlist. The round's playlist is created first if it doesn't exist
    yet (and saved on active_round). If the player is replacing an earlier song, that song is removed, but
    only once the new one is in (or is going to be saved anyway because the quota ran out): if the new song
    is refused, the player keeps their earlier one, so it has to stay in the playlist.

    Blocking (YouTube API calls): run it with asyncio.to_thread.
    """
    playlist_id = active_round.playlist_id
    try:
        if not playlist_id:
            playlist_id = create_listen_game_playlist(host_name)
            if not playlist_id:
                return PlaylistResult(PlaylistOutcome.CREATE_FAILED, None)
            update_round_playlist_db(active_round.round_id, playlist_id)
            active_round.playlist_id = playlist_id
            previous_video_id = None        # it can't be in a playlist that has only just been made

        if not add_video_to_playlist(playlist_id, video_id):
            return PlaylistResult(PlaylistOutcome.ADD_FAILED, playlist_id)
        outcome = PlaylistOutcome.ADDED

    except QuotaExceededError:
        outcome = PlaylistOutcome.QUOTA_EXCEEDED
    except YouTubeUnavailableError:
        return PlaylistResult(PlaylistOutcome.YOUTUBE_UNAVAILABLE, playlist_id)

    old_song_left = bool(playlist_id and previous_video_id) and not _remove_old_song(playlist_id, previous_video_id)
    return PlaylistResult(outcome, playlist_id, old_song_left)


def _remove_old_song(playlist_id: str, video_id: str) -> bool:
    """Takes a replaced song out of the playlist. A failure must not undo the swap, so it only returns False."""
    try:
        removed = remove_video_from_playlist(playlist_id, video_id)
    except YouTubeUnavailableError:
        removed = False
    if not removed:
        logger.warning("Failed to remove old video %s during swap.", video_id)
    return removed
