"""Database operations for core bot management."""

import enum
from dataclasses import dataclass
from datetime import date, datetime, timezone, timedelta
from config import Database
from db.connection import db_connection
from utils.timestamps import format_db_timestamp, parse_db_timestamp

def save_bot_status_db(status_text: str, days: int) -> None:
    """Saves a new status to the ledger."""
    with db_connection(Database.BOT) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO statuses (status_text, max_duration_days)
            VALUES (?, ?)
        """, (status_text, days))

def get_active_bot_status_db() -> str | None:
    """
    Fetches the most recent status.
    Returns None if there are no statuses or if the latest one has expired.
    """
    with db_connection(Database.BOT, row_factory=True) as conn:
        cursor = conn.cursor()

        # Grab the absolute latest status
        cursor.execute("""
            SELECT status_text, max_duration_days, created_at
            FROM statuses
            ORDER BY created_at DESC, id DESC  -- created_at is to the second, so the newest row wins a tie
            LIMIT 1
        """)

        row = cursor.fetchone()
        if not row:
            return None

        created_at = parse_db_timestamp(row['created_at'])

        # Check expiration
        expiration_date = created_at + timedelta(days=row['max_duration_days'])
        now = datetime.now(timezone.utc)

        if now <= expiration_date:
            return row['status_text']

        # The latest status has expired
        return None

def was_event_notified_db(event_id: int, start_time: datetime) -> bool:
    """
    True if the reminder thread for this date of the scheduled event has already been posted. A repeating
    event keeps its ID for every date, so each start time is reminded separately.
    """
    with db_connection(Database.BOT) as conn:
        row = conn.execute("SELECT 1 FROM notified_events WHERE event_id = ? AND start_time = ?",
                           (event_id, format_db_timestamp(start_time))).fetchone()
        return row is not None

def mark_event_notified_db(event_id: int, start_time: datetime) -> None:
    """Records that the reminder thread for this date of the scheduled event has been posted."""
    with db_connection(Database.BOT) as conn:
        conn.execute("INSERT OR IGNORE INTO notified_events (event_id, start_time) VALUES (?, ?)",
                     (event_id, format_db_timestamp(start_time)))

def was_potpourri_reminded_db(event_date: date) -> bool:
    """True if the picks reminder for the K-Potpourri on this date has already been posted."""
    with db_connection(Database.BOT) as conn:
        row = conn.execute("SELECT 1 FROM potpourri_reminders WHERE event_date = ?",
                           (event_date.isoformat(),)).fetchone()
        return row is not None

def mark_potpourri_reminded_db(event_date: date) -> None:
    """Records that the picks reminder for the K-Potpourri on this date has been posted."""
    with db_connection(Database.BOT) as conn:
        conn.execute("INSERT OR IGNORE INTO potpourri_reminders (event_date) VALUES (?)", (event_date.isoformat(),))


class EndOfYearPostKind(enum.StrEnum):
    """The end of year posts that carry buttons."""
    SUGGESTIONS = 'suggestions'
    NOMINATIONS = 'nominations'
    VOTING = 'voting'


@dataclass(frozen=True)
class EndOfYearPost:
    """Where an end of year post with buttons was sent."""
    kind: EndOfYearPostKind
    channel_id: int
    message_id: int


def record_end_of_year_post(award_year: int, kind: EndOfYearPostKind, channel_id: int, message_id: int) -> None:
    """Remembers a posted end of year hub so it can be closed later."""
    with db_connection(Database.BOT) as conn:
        conn.execute("""
            INSERT OR IGNORE INTO end_of_year_posts (message_id, channel_id, award_year, kind)
            VALUES (?, ?, ?, ?)
        """, (message_id, channel_id, award_year, str(kind)))

def get_end_of_year_posts(award_year: int) -> list[EndOfYearPost]:
    """The year's end of year hubs, oldest first."""
    with db_connection(Database.BOT) as conn:
        rows = conn.execute("""
            SELECT kind, channel_id, message_id FROM end_of_year_posts
            WHERE award_year = ? ORDER BY posted_at, message_id
        """, (award_year,)).fetchall()
        return [EndOfYearPost(EndOfYearPostKind(kind), channel_id, message_id) for kind, channel_id, message_id in rows]

def close_end_of_year(award_year: int) -> bool:
    """Closes the year's festivities. Returns False if they were already closed."""
    with db_connection(Database.BOT) as conn:
        cursor = conn.execute("INSERT OR IGNORE INTO end_of_year_closed (award_year) VALUES (?)", (award_year,))
        return cursor.rowcount == 1

def is_end_of_year_closed(award_year: int) -> bool:
    """True once the year's festivities have been closed with /end-of-year-close."""
    with db_connection(Database.BOT) as conn:
        row = conn.execute("SELECT 1 FROM end_of_year_closed WHERE award_year = ?", (award_year,)).fetchone()
        return row is not None


@dataclass(frozen=True)
class SecretPoll:
    """A secret poll. Its options are numbered from 0 in the order they were given."""
    poll_id: int
    title: str
    created_by: int
    channel_id: int
    message_id: int | None
    closes_at: datetime
    closed: bool


class SecretVoteResult(enum.Enum):
    """What record_secret_vote did."""
    VOTED = "voted"
    CLOSED = "closed"             # the poll is closed or past its closing time
    NO_SUCH_OPTION = "no_such_option"


def _secret_poll(row) -> SecretPoll:
    poll_id, title, created_by, channel_id, message_id, closes_at, closed = row
    return SecretPoll(poll_id, title, created_by, channel_id, message_id, parse_db_timestamp(closes_at), bool(closed))


_SECRET_POLL_COLUMNS = "poll_id, title, created_by, channel_id, message_id, closes_at, closed"


def create_secret_poll(title: str, options: list[str], created_by: int, channel_id: int,
                       closes_at: datetime) -> int:
    """Saves a new secret poll and its options (not yet posted), and returns its ID."""
    with db_connection(Database.BOT) as conn:
        cursor = conn.execute("""
            INSERT INTO secret_polls (title, created_by, channel_id, closes_at) VALUES (?, ?, ?, ?)
        """, (title, created_by, channel_id, format_db_timestamp(closes_at)))
        poll_id = cursor.lastrowid
        conn.executemany("INSERT INTO secret_poll_options (poll_id, position, label) VALUES (?, ?, ?)",
                         [(poll_id, position, label) for position, label in enumerate(options)])
        return poll_id

def set_secret_poll_message(poll_id: int, message_id: int) -> None:
    """Records the message the poll was posted in."""
    with db_connection(Database.BOT) as conn:
        conn.execute("UPDATE secret_polls SET message_id = ? WHERE poll_id = ?", (message_id, poll_id))

def delete_secret_poll(poll_id: int) -> None:
    """Deletes a poll and everything under it (for a poll that could not be posted)."""
    with db_connection(Database.BOT) as conn:
        conn.execute("DELETE FROM secret_polls WHERE poll_id = ?", (poll_id,))

def get_secret_poll(poll_id: int) -> SecretPoll | None:
    """The poll, or None if there is no poll with that ID."""
    with db_connection(Database.BOT) as conn:
        row = conn.execute(f"SELECT {_SECRET_POLL_COLUMNS} FROM secret_polls WHERE poll_id = ?",
                           (poll_id,)).fetchone()
        return _secret_poll(row) if row else None

def get_recent_secret_polls(limit: int = 25) -> list[SecretPoll]:
    """The newest polls first, for picking one in a command."""
    with db_connection(Database.BOT) as conn:
        rows = conn.execute(f"SELECT {_SECRET_POLL_COLUMNS} FROM secret_polls ORDER BY poll_id DESC LIMIT ?",
                            (limit,)).fetchall()
        return [_secret_poll(row) for row in rows]

def get_secret_poll_options(poll_id: int) -> list[str]:
    """The poll's option labels, in order."""
    with db_connection(Database.BOT) as conn:
        rows = conn.execute("SELECT label FROM secret_poll_options WHERE poll_id = ? ORDER BY position",
                            (poll_id,)).fetchall()
        return [row[0] for row in rows]

def record_secret_vote(poll_id: int, user_id: int, position: int, now: datetime) -> SecretVoteResult:
    """
    Saves a member's vote, replacing any earlier one, as long as the poll is still open at `now`
    (checked in the same transaction, so a vote can't land after the poll closes).
    """
    with db_connection(Database.BOT) as conn:
        conn.execute("BEGIN IMMEDIATE")
        is_open = conn.execute("SELECT 1 FROM secret_polls WHERE poll_id = ? AND closed = 0 AND closes_at > ?",
                               (poll_id, format_db_timestamp(now))).fetchone()
        if not is_open:
            return SecretVoteResult.CLOSED
        option = conn.execute("SELECT 1 FROM secret_poll_options WHERE poll_id = ? AND position = ?",
                              (poll_id, position)).fetchone()
        if not option:
            return SecretVoteResult.NO_SUCH_OPTION
        conn.execute("""
            INSERT INTO secret_poll_votes (poll_id, user_id, position) VALUES (?, ?, ?)
            ON CONFLICT (poll_id, user_id) DO UPDATE SET position = excluded.position, voted_at = CURRENT_TIMESTAMP
        """, (poll_id, user_id, position))
        return SecretVoteResult.VOTED

def get_secret_poll_counts(poll_id: int) -> list[tuple[str, int]]:
    """Every option with its number of votes (0 included), in the order the options were given."""
    with db_connection(Database.BOT) as conn:
        rows = conn.execute("""
            SELECT o.label, COUNT(v.user_id)
            FROM secret_poll_options o
            LEFT JOIN secret_poll_votes v ON v.poll_id = o.poll_id AND v.position = o.position
            WHERE o.poll_id = ?
            GROUP BY o.position
            ORDER BY o.position
        """, (poll_id,)).fetchall()
        return list(rows)

def get_due_secret_polls(now: datetime) -> list[SecretPoll]:
    """Open polls whose closing time has passed."""
    with db_connection(Database.BOT) as conn:
        rows = conn.execute(f"""
            SELECT {_SECRET_POLL_COLUMNS} FROM secret_polls
            WHERE closed = 0 AND closes_at <= ? ORDER BY closes_at, poll_id
        """, (format_db_timestamp(now),)).fetchall()
        return [_secret_poll(row) for row in rows]

def mark_secret_poll_closed(poll_id: int) -> bool:
    """Closes the poll. Returns False if it was already closed, so its results are only sent once."""
    with db_connection(Database.BOT) as conn:
        cursor = conn.execute("UPDATE secret_polls SET closed = 1 WHERE poll_id = ? AND closed = 0", (poll_id,))
        return cursor.rowcount == 1
