"""Database operations for K-Potpourri: members' picks, and the videos of every playlist."""

import enum
from collections.abc import Sequence
from dataclasses import dataclass

from config import Database
from db.connection import db_connection

# A video can't be picked again while it is in one of this many latest playlists
RECENT_PLAYLISTS = 5


@dataclass(frozen=True)
class PotpourriEvent:
    """A K-Potpourri. Its picks post and playlist are None until they exist."""
    number: int
    channel_id: int | None
    message_id: int | None
    playlist_id: str | None
    closed: bool


@dataclass(frozen=True)
class Pick:
    """A video a member picked. The title is None if YouTube couldn't be asked for it."""
    video_id: str
    title: str | None = None


class VideoStatus(enum.StrEnum):
    """How far a playlist's video has got."""
    PENDING = 'pending'
    ADDED = 'added'
    FAILED = 'failed'     # YouTube refused it, so it wasn't played


@dataclass(frozen=True)
class PlaylistVideo:
    """One video of a playlist. user_id is None when who picked it isn't known (imported playlists)."""
    position: int
    video_id: str
    user_id: int | None
    title: str | None
    status: VideoStatus = VideoStatus.PENDING


@dataclass(frozen=True)
class PastUse:
    """The latest other K-Potpourri a video was played in, and whether that is too recent to repeat it."""
    number: int
    recent: bool


def open_event(number: int) -> None:
    """Starts taking picks for a K-Potpourri. Does nothing if it is already known."""
    with db_connection(Database.POTPOURRI) as conn:
        conn.execute("INSERT OR IGNORE INTO potpourri_events (number) VALUES (?)", (number,))


def get_event(number: int) -> PotpourriEvent | None:
    """The K-Potpourri with this number, or None if the bot doesn't know it."""
    with db_connection(Database.POTPOURRI) as conn:
        row = conn.execute("""
            SELECT number, channel_id, message_id, playlist_id, picks_closed_at IS NOT NULL
            FROM potpourri_events WHERE number = ?
        """, (number,)).fetchone()
        return PotpourriEvent(*row[:4], closed=bool(row[4])) if row else None


def get_unfinished_events() -> list[int]:
    """The K-Potpourris still taking picks, or whose playlist stopped partway, lowest number first."""
    with db_connection(Database.POTPOURRI) as conn:
        rows = conn.execute("""
            SELECT number FROM potpourri_events AS e
            WHERE picks_closed_at IS NULL OR EXISTS (
                SELECT 1 FROM potpourri_playlist_videos AS v WHERE v.number = e.number AND v.status = 'pending')
            ORDER BY number
        """).fetchall()
        return [row[0] for row in rows]


def set_picks_post(number: int, channel_id: int, message_id: int) -> None:
    """Records where the post with the picks button is."""
    with db_connection(Database.POTPOURRI) as conn:
        conn.execute("UPDATE potpourri_events SET channel_id = ?, message_id = ? WHERE number = ?",
                     (channel_id, message_id, number))


def set_playlist_id(number: int, playlist_id: str) -> None:
    """Records the YouTube playlist made for a K-Potpourri."""
    with db_connection(Database.POTPOURRI) as conn:
        conn.execute("UPDATE potpourri_events SET playlist_id = ? WHERE number = ?", (playlist_id, number))


def save_picks(number: int, user_id: int, picks: Sequence[Pick]) -> bool:
    """
    Replaces a member's picks, in the order given (none at all withdraws them). Returns False, changing
    nothing, if the K-Potpourri isn't taking picks. Check get_taken_videos first: a video another member
    has already picked breaks the table's UNIQUE rule and raises.
    """
    with db_connection(Database.POTPOURRI) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM potpourri_events WHERE number = ? AND picks_closed_at IS NULL",
                            (number,)).fetchone():
            return False
        conn.execute("DELETE FROM potpourri_picks WHERE number = ? AND user_id = ?", (number, user_id))
        conn.executemany("""
            INSERT INTO potpourri_picks (number, user_id, position, video_id, title) VALUES (?, ?, ?, ?, ?)
        """, [(number, user_id, position, pick.video_id, pick.title) for position, pick in enumerate(picks, start=1)])
        return True


def get_picks(number: int) -> dict[int, list[Pick]]:
    """Everyone's picks for a K-Potpourri: {user ID: their picks in their order}."""
    with db_connection(Database.POTPOURRI) as conn:
        rows = conn.execute("""
            SELECT user_id, video_id, title FROM potpourri_picks WHERE number = ? ORDER BY user_id, position
        """, (number,)).fetchall()
    picks: dict[int, list[Pick]] = {}
    for user_id, video_id, title in rows:
        picks.setdefault(user_id, []).append(Pick(video_id, title))
    return picks


def get_taken_videos(number: int, user_id: int) -> set[str]:
    """The videos other members have already picked for a K-Potpourri."""
    with db_connection(Database.POTPOURRI) as conn:
        rows = conn.execute("SELECT video_id FROM potpourri_picks WHERE number = ? AND user_id <> ?",
                            (number, user_id)).fetchall()
        return {row[0] for row in rows}


def get_past_uses(number: int, video_ids: Sequence[str]) -> dict[str, PastUse]:
    """
    Which of these videos are in another K-Potpourri's playlist: {video ID: its latest use}. A video that
    YouTube refused, or whose member was skipped, was never played, so it isn't in the result.
    """
    marks = ", ".join("?" for _ in video_ids)
    with db_connection(Database.POTPOURRI) as conn:
        recent = {row[0] for row in conn.execute("""
            SELECT DISTINCT number FROM potpourri_playlist_videos WHERE number <> ? ORDER BY number DESC LIMIT ?
        """, (number, RECENT_PLAYLISTS))}
        rows = conn.execute(f"""
            SELECT video_id, MAX(number) FROM potpourri_playlist_videos
            WHERE number <> ? AND status <> 'failed' AND video_id IN ({marks})
            GROUP BY video_id
        """, (number, *video_ids)).fetchall()
        return {video_id: PastUse(last, last in recent) for video_id, last in rows}


def start_playlist(number: int, videos: Sequence[tuple[int, Pick]]) -> bool:
    """
    Closes a K-Potpourri's picks and saves its playlist's (user ID, pick) videos in order, ready to be sent to
    YouTube. Returns False, changing nothing, if its picks were already closed.
    """
    with db_connection(Database.POTPOURRI) as conn:
        closed = conn.execute("""
            UPDATE potpourri_events SET picks_closed_at = CURRENT_TIMESTAMP
            WHERE number = ? AND picks_closed_at IS NULL
        """, (number,))
        if closed.rowcount == 0:
            return False
        conn.executemany("""
            INSERT INTO potpourri_playlist_videos (number, position, video_id, user_id, title) VALUES (?, ?, ?, ?, ?)
        """, [(number, position, pick.video_id, user_id, pick.title)
              for position, (user_id, pick) in enumerate(videos, start=1)])
        return True


def get_playlist_videos(number: int) -> list[PlaylistVideo]:
    """The videos of a K-Potpourri's playlist, in order."""
    with db_connection(Database.POTPOURRI) as conn:
        rows = conn.execute("""
            SELECT position, video_id, user_id, title, status FROM potpourri_playlist_videos
            WHERE number = ? ORDER BY position
        """, (number,)).fetchall()
        return [PlaylistVideo(*row[:4], status=VideoStatus(row[4])) for row in rows]


def set_video_status(number: int, position: int, status: VideoStatus) -> None:
    """Records whether YouTube took a playlist's video."""
    with db_connection(Database.POTPOURRI) as conn:
        conn.execute("UPDATE potpourri_playlist_videos SET status = ? WHERE number = ? AND position = ?",
                     (str(status), number, position))
