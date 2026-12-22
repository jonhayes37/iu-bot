"""Creates the SQLite databases and brings older ones up to date."""

import contextlib
import logging
import os
import sqlite3

from config import Database
from db.connection import ensure_column

logger = logging.getLogger('iu-bot')

# CREATE TABLE IF NOT EXISTS won't add a column to a table that already exists, so columns added
# after a database was first created are patched in here: (database, table, column, column type).
# Remove an entry once every live database has its column (new ones get it from the schema).
COLUMN_MIGRATIONS: list[tuple[Database, str, str, str]] = []


def initialize_databases():
    """Creates every configured database from its schema file, then applies column migrations."""
    logger.info("Initializing databases...")
    failed: list[str] = []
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
            failed.append(db.value)
        except Exception as e:
            logger.error("Failed to initialize DB at %s: %s", db_path, e)
            failed.append(db.value)

    # Each migration is a no-op once the column exists, so this is safe to run on every startup.
    for db, table, column, column_type in COLUMN_MIGRATIONS:
        if not db.path:
            continue
        try:
            ensure_column(db, table, column, column_type)
        except Exception as e:
            logger.error("Failed to add %s.%s to the %s database: %s", table, column, db.value, e)
            failed.append(db.value)

    if failed:
        logger.error("Not every database was initialized. Failed (see the errors above): %s",
                     ", ".join(dict.fromkeys(failed)))
    else:
        logger.info("All databases initialized successfully.")


def _check_foreign_keys(conn: sqlite3.Connection, db: Database):
    """Reports rows that break the schema's foreign keys, which are now enforced on every write."""
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        logger.warning("The %s database has %d rows that reference rows that don't exist (first: %s).",
                       db.value, len(violations), tuple(violations[0]))
