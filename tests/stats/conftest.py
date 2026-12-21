"""Fixtures for the stats/ tests."""

import contextlib
import sqlite3
import textwrap
from pathlib import Path

import pytest

from utils.nominees import parse_nominee

SCHEMAS = Path(__file__).resolve().parents[2] / "iu" / "db" / "schema"


@pytest.fixture(name="list_file")
def make_list_file(tmp_path):
    """Writes text (dedented) to a file in tmp_path and returns its path."""
    def write(text: str, name: str = "event_2026_stats.txt"):
        path = tmp_path / name
        path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
        return path
    return write


class Snapshot:
    """A made-up snapshot of the bot's hmas.db and hall_of_fame.db. Artists are read from the names, as the bot does."""

    def __init__(self, folder):
        self.folder = folder
        for name in ("hmas", "hall_of_fame"):
            schema = (SCHEMAS / f"{name}.sql").read_text(encoding="utf-8")
            self._run(lambda conn, script=schema: conn.executescript(script), f"{name}.db")

    def _run(self, action, database="hmas.db"):
        with contextlib.closing(sqlite3.connect(self.folder / database)) as conn:
            action(conn)
            conn.commit()

    def award(self, year, category_id, nominees, *, winners, ballots=(), tiebreak=None):
        """Adds one award with its nominees, winners and (1st, 2nd, 3rd) ballots."""
        def add(conn):
            for name in nominees:
                conn.execute("INSERT INTO hma_final_nominees VALUES (?, ?, ?)", (category_id, year, name))
                artists = parse_nominee(name, category_id)
                conn.executemany("INSERT INTO hma_nominee_artists VALUES (?, ?, ?, ?, ?)",
                                 [(year, category_id, name, act, "credited") for act in artists.credited]
                                 + [(year, category_id, name, act, "related") for act in artists.related])
            conn.executemany("INSERT INTO hma_winners VALUES (?, ?, ?, ?)",
                             [(year, category_id, name, tiebreak) for name in winners])
            conn.executemany("INSERT INTO hma_votes VALUES (?, ?, ?, ?, ?, ?, NULL)",
                             [(voter, year, category_id, *choices) for voter, choices in enumerate(ballots)])
        self._run(add)

    def induct(self, table, name, year):
        """Adds someone to hall_of_famers or lifetime_achievers."""
        self._run(lambda conn: conn.execute(f"INSERT INTO {table} VALUES (?, ?)", (name, year)), "hall_of_fame.db")


@pytest.fixture(name="snapshot")
def make_snapshot(tmp_path):
    """An empty snapshot to add awards and inductees to."""
    return Snapshot(tmp_path)
