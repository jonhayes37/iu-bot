"""
ONE-TIME: adds the K-Potpourri playlists from before the bot kept track, and the picks for 37 that were already in
the spreadsheet, when the bot starts.

Once the log says they were added, delete this file, potpourri_seed.sql, tests/db/test_potpourri_seed.py and
the two lines in main.py that use it.
"""

import contextlib
import logging
import sqlite3
from pathlib import Path

from config import Database

logger = logging.getLogger('iu-bot')

SEED_PATH = Path(__file__).with_name('potpourri_seed.sql')


def seed_potpourri_history() -> None:
    """Runs the seed, all or nothing. A failure is logged and doesn't stop the bot; the next start tries again."""
    if not Database.POTPOURRI.path or not SEED_PATH.is_file():
        return
    try:
        # Closing without reaching the script's COMMIT undoes everything it did
        with contextlib.closing(sqlite3.connect(Database.POTPOURRI.path)) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            before = conn.total_changes
            conn.executescript(SEED_PATH.read_text(encoding='utf-8'))
            added = conn.total_changes - before
            playlists, videos = conn.execute("""
                SELECT COUNT(DISTINCT number), COUNT(*) FROM potpourri_playlist_videos WHERE number <= 36
            """).fetchone()
            picks = conn.execute("SELECT COUNT(*) FROM potpourri_picks WHERE number = 37").fetchone()[0]
        logger.info("K-Potpourri history: added %d rows; it now has %d past playlists with %d videos, and %d picks "
                    "for 37.", added, playlists, videos, picks)
    except (sqlite3.Error, OSError):
        logger.exception("Couldn't add the K-Potpourri history, so old videos won't be recognised as repeats.")
