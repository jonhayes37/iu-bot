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
    """A made-up snapshot of the bot's hmas.db. Artists are read from the names, as the bot does."""

    def __init__(self, folder):
        self.folder = folder
        self._run(lambda conn: conn.executescript((SCHEMAS / "hmas.sql").read_text(encoding="utf-8")))

    def _run(self, action):
        with contextlib.closing(sqlite3.connect(self.folder / "hmas.db")) as conn:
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


@pytest.fixture(name="snapshot")
def make_snapshot(tmp_path):
    """An empty snapshot to add awards to."""
    return Snapshot(tmp_path)
