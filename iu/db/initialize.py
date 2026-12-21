"""Creates the SQLite databases and brings older ones up to date."""

import contextlib
import logging
import os
import sqlite3

from config import Database
from db.connection import ensure_column

logger = logging.getLogger('iu-bot')

# The current definition of new_releases (keep in step with db/schema/releases.sql). Used to rebuild
# databases created when message_id was UNIQUE on its own, which allowed only one link per message.
_NEW_RELEASES_TABLE_SQL = """
    CREATE TABLE new_releases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        video_id TEXT UNIQUE NOT NULL,
        original_url TEXT NOT NULL,
        message_id TEXT NOT NULL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        processed BOOLEAN DEFAULT 0,
        UNIQUE (message_id, video_id)
    )
"""

# The current definition of notified_events (keep in step with db/schema/bot.sql). Used to rebuild
# databases created when event_id alone was the key, which reminded a repeating event only once.
_NOTIFIED_EVENTS_TABLE_SQL = """
    CREATE TABLE notified_events (
        event_id INTEGER NOT NULL,
        start_time TIMESTAMP NOT NULL,
        notified_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (event_id, start_time)
    )
"""

# The current definitions of the ballot tables (keep in step with db/schema/hmas.sql and hall_of_fame.sql):
# (database, table, definition). Used to rebuild databases created when every ballot needed all three choices.
BALLOT_TABLES = [
    (Database.HMAS, "hma_votes", """
        CREATE TABLE hma_votes (
            user_id INTEGER NOT NULL,
            award_year INTEGER NOT NULL,
            category_id TEXT NOT NULL,
            first_choice TEXT NOT NULL,
            second_choice TEXT,
            third_choice TEXT,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, award_year, category_id)
        )
    """),
    (Database.HALL_OF_FAME, "hall_of_fame_votes", """
        CREATE TABLE hall_of_fame_votes (
            user_id INTEGER NOT NULL,
            award_year INTEGER NOT NULL,
            first_choice TEXT NOT NULL,
            second_choice TEXT,
            third_choice TEXT,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, award_year)
        )
    """),
]

# CREATE TABLE IF NOT EXISTS won't add a column to a table that already exists, so columns added
# after a database was first created are patched in here: (database, table, column, column type).
COLUMN_MIGRATIONS = [
    # tournaments.db predates the `description` column that create_tournament() writes to.
    (Database.TOURNAMENTS, "tournaments", "description", "TEXT"),
    # Tracks how far an interrupted listen game reveal got, so it can resume.
    (Database.LISTEN_GAME, "listen_rounds", "reveal_step", "INTEGER NOT NULL DEFAULT 0"),
]


def initialize_databases():
    """Creates every configured database from its schema file, then applies column migrations."""
    logger.info("Initializing databases...")
    for db in Database:
        db_path = db.path
        if not db_path:
            logger.info("skipping the %s database: %s is not set", db.value, db.env_var)
            continue

        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        try:
            with open(db.schema_path, 'r', encoding='utf-8') as file:
                schema_script = file.read()
            with contextlib.closing(sqlite3.connect(db_path)) as conn:
                conn.executescript(schema_script)
                conn.commit()
                _check_foreign_keys(conn, db)
        except FileNotFoundError:
            logger.critical("Error: Could not find schema file at %s", db.schema_path)
        except Exception as e:
            logger.error("Failed to initialize DB at %s: %s", db_path, e)

    # Each migration is a no-op once the column exists, so this is safe to run on every startup.
    for db, table, column, column_type in COLUMN_MIGRATIONS:
        if not db.path:
            continue
        try:
            ensure_column(db, table, column, column_type)
        except Exception as e:
            logger.error("Failed to add %s.%s to the %s database: %s", table, column, db.value, e)

    if Database.RELEASES.path:
        try:
            _allow_several_releases_per_message(Database.RELEASES.path)
        except Exception as e:
            logger.error("Failed to update the new_releases table: %s", e)

    if Database.BOT.path:
        try:
            _remind_each_date_of_repeating_events(Database.BOT.path)
        except Exception as e:
            logger.error("Failed to update the notified_events table: %s", e)

    for db, table, table_sql in BALLOT_TABLES:
        if not db.path:
            continue
        try:
            _allow_partial_ballots(db.path, table, table_sql)
        except Exception as e:
            logger.error("Failed to update the %s table: %s", table, e)

    if Database.HMAS.path:
        try:
            _move_winner_artists(Database.HMAS.path)
        except Exception as e:
            logger.error("Failed to move the hma_winner_artists rows: %s", e)

    logger.info("All databases initialized successfully.")


def _check_foreign_keys(conn: sqlite3.Connection, db: Database):
    """Reports rows that break the schema's foreign keys, which are now enforced on every write."""
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        logger.warning("The %s database has %d rows that reference rows that don't exist (first: %s).",
                       db.value, len(violations), tuple(violations[0]))


def _has_unique_index(conn: sqlite3.Connection, table: str, columns: list[str]) -> bool:
    """True if the table has a UNIQUE constraint on exactly these columns."""
    for _, index_name, is_unique, *_ in conn.execute(f"PRAGMA index_list({table})").fetchall():
        index_columns = [row[2] for row in conn.execute(f"PRAGMA index_info({index_name})").fetchall()]
        if is_unique and index_columns == columns:
            return True
    return False


def _allow_several_releases_per_message(db_path: str):
    """
    Rebuilds new_releases so message_id is no longer UNIQUE by itself. SQLite can't drop a
    constraint in place, so the rows are copied into a new table inside one transaction: either
    everything is swapped or nothing changes. A no-op once the table has been rebuilt.
    """
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        if not _has_unique_index(conn, "new_releases", ["message_id"]):
            return

        backup_path = f"{db_path}.before-release-migration"
        if not os.path.exists(backup_path):
            with contextlib.closing(sqlite3.connect(backup_path)) as backup:
                conn.backup(backup)
            logger.info("Saved a copy of the releases database to %s", backup_path)

        conn.execute("BEGIN")
        try:
            conn.execute("ALTER TABLE new_releases RENAME TO new_releases_old")
            conn.execute(_NEW_RELEASES_TABLE_SQL)
            conn.execute("""
                INSERT INTO new_releases (id, video_id, original_url, message_id, timestamp, processed)
                SELECT id, video_id, original_url, message_id, timestamp, processed FROM new_releases_old
            """)
            conn.execute("DROP TABLE new_releases_old")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_unprocessed_releases ON new_releases(processed)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_video_id ON new_releases(video_id)")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        logger.info("Rebuilt new_releases so one message can hold several links.")


def _remind_each_date_of_repeating_events(db_path: str):
    """
    Rebuilds notified_events so its key is the event and its start time, not the event alone: a repeating
    event keeps one ID for every date, so the old table reminded it only once. The old rows don't say
    which date they were for, so they are dropped (a copy of the database is kept first). A no-op once
    the table has been rebuilt.
    """
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(notified_events)").fetchall()]
        if not columns or "start_time" in columns:
            return          # no table to update (the schema wasn't applied), or already rebuilt

        backup_path = f"{db_path}.before-event-migration"
        if not os.path.exists(backup_path):
            with contextlib.closing(sqlite3.connect(backup_path)) as backup:
                conn.backup(backup)
            logger.info("Saved a copy of the bot database to %s", backup_path)

        conn.execute("BEGIN")
        try:
            conn.execute("DROP TABLE notified_events")
            conn.execute(_NOTIFIED_EVENTS_TABLE_SQL)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        logger.info("Rebuilt notified_events so each date of a repeating event gets its reminder.")


def _allow_partial_ballots(db_path: str, table: str, table_sql: str):
    """
    Rebuilds a ballot table so the 2nd and 3rd choices may be NULL, as on some ballots from before the bot.
    Every ballot is copied into the new table inside one transaction, which is undone if any would be
    missing. A no-op once the table has been rebuilt.
    """
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        required = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall() if row[3]}
        if "second_choice" not in required:
            return          # no table to update (the schema wasn't applied), or already rebuilt

        backup_path = f"{db_path}.before-partial-ballots"
        if not os.path.exists(backup_path):
            with contextlib.closing(sqlite3.connect(backup_path)) as backup:
                conn.backup(backup)
            logger.info("Saved a copy of the database to %s", backup_path)

        columns = ", ".join(row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall())
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(f"ALTER TABLE {table} RENAME TO {table}_old")
            conn.execute(table_sql)
            copied = conn.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM {table}_old").rowcount
            ballots = conn.execute(f"SELECT COUNT(*) FROM {table}_old").fetchone()[0]
            if copied != ballots:
                raise sqlite3.IntegrityError(f"copied {copied} of {ballots} ballots")
            conn.execute(f"DROP TABLE {table}_old")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        logger.info("Rebuilt %s so a ballot can leave out its 2nd or 3rd choice (%d ballots kept).", table, copied)


def _move_winner_artists(db_path: str):
    """
    Moves hma_winner_artists into hma_nominee_artists, which holds the same rows for every nominee, not only
    the winners. The old table is dropped only once every one of its rows is in the new one; otherwise
    nothing changes. A no-op once it has been moved.
    """
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        if not conn.execute("PRAGMA table_info(hma_winner_artists)").fetchall():
            return

        backup_path = f"{db_path}.before-nominee-artists"
        if not os.path.exists(backup_path):
            with contextlib.closing(sqlite3.connect(backup_path)) as backup:
                conn.backup(backup)
            logger.info("Saved a copy of the database to %s", backup_path)

        conn.execute("PRAGMA foreign_keys = ON")    # a winner that isn't a nominee stops the move
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("""
                INSERT INTO hma_nominee_artists (award_year, category_id, nominee_name, artist, relation)
                SELECT award_year, category_id, winner_name, artist, relation FROM hma_winner_artists
                WHERE true ON CONFLICT DO NOTHING
            """)
            total, moved = conn.execute("""
                SELECT COUNT(*), COUNT(new.artist) FROM hma_winner_artists AS old
                LEFT JOIN hma_nominee_artists AS new
                    ON new.award_year = old.award_year AND new.category_id = old.category_id
                    AND new.nominee_name = old.winner_name AND new.artist = old.artist AND new.relation = old.relation
            """).fetchone()
            if moved != total:
                raise sqlite3.IntegrityError(f"only {moved} of {total} rows would be kept")
            conn.execute("DROP TABLE hma_winner_artists")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        logger.info("Moved hma_winner_artists into hma_nominee_artists (%d rows kept).", total)
