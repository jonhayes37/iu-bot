"""
Reads the snapshot of the bot's databases (`make db-snapshot`). The only place in stats/ with SQL.

The snapshot is opened read-only. What the reports get is plain data, with the quirks dealt with here:
- 2020's ballots were anonymous and weren't kept, so its awards have no ballots.
- Up to 2023 some ballots leave out the 2nd or 3rd choice.
- Winners are the official ones, which can differ from the ballots when a tie was settled another way.
- Awards given to something other than an artist (Least Bad Label) are left out.
"""

import contextlib
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

SNAPSHOT_DIR = Path(__file__).resolve().parent.parent / "data" / "db"
NOT_ARTISTS = ("least_bad_label",)
POINTS = (3, 2, 1)


class SnapshotMissingError(RuntimeError):
    """There is no usable snapshot."""


@dataclass
class Nominee:
    """One nominee of one award. `places` is how many ballots put it 1st, 2nd and 3rd."""
    name: str
    credited: tuple[str, ...] = ()
    related: tuple[str, ...] = ()
    won: bool = False
    places: list[int] = field(default_factory=lambda: [0, 0, 0])

    @property
    def points(self) -> int:
        return sum(points * count for points, count in zip(POINTS, self.places))

    @property
    def standing(self) -> tuple[int, ...]:
        """What orders the nominees: points, then the most 1st choices, then 2nd, then 3rd."""
        return self.points, *self.places


@dataclass
class Award:
    """One award in one year, with everybody nominated for it. `ballots` is how many people voted for it."""
    year: int
    category_id: str
    name: str
    family: str
    nominees: list[Nominee]
    ballots: int = 0
    tiebreak: str | None = None

    @property
    def winners(self) -> list[Nominee]:
        return [nominee for nominee in self.nominees if nominee.won]


@contextlib.contextmanager
def open_snapshot(name: str, folder: Path = SNAPSHOT_DIR) -> Iterator[sqlite3.Connection]:
    path = folder / name
    if not path.is_file():
        raise SnapshotMissingError(f"{path} doesn't exist. Run `make db-snapshot` first.")
    with contextlib.closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        yield conn


def load_inductees(folder: Path = SNAPSHOT_DIR) -> list[tuple[str, str]]:
    """Everyone inducted and as what, e.g. ("BTS", "Hall of Fame 2020"). Someone in both lists is there twice."""
    with open_snapshot("hall_of_fame.db", folder) as conn:
        return conn.execute("""
            SELECT name, 'Hall of Fame ' || year_inducted FROM hall_of_famers
            UNION ALL
            SELECT name, 'Lifetime Achievement ' || year_inducted FROM lifetime_achievers
        """).fetchall()


def load_awards(folder: Path = SNAPSHOT_DIR) -> list[Award]:
    """Every HMA that has a winner, oldest first."""
    with open_snapshot("hmas.db", folder) as conn:
        tables = {name for name, in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "hma_nominee_artists" not in tables:
            raise SnapshotMissingError("The snapshot is from before hma_nominee_artists existed. "
                                       "Run `make db-snapshot` for a new one.")
        categories = {category_id: (name, family) for category_id, name, family in conn.execute(
            "SELECT category_id, name, family_id FROM hma_categories")}
        artists: dict[tuple, dict[str, list[str]]] = defaultdict(lambda: {"credited": [], "related": []})
        for *nominee, artist, relation in conn.execute("""
            SELECT award_year, category_id, nominee_name, artist, relation FROM hma_nominee_artists ORDER BY rowid
        """):
            artists[tuple(nominee)][relation].append(artist)
        tiebreaks = {tuple(winner): tiebreak for *winner, tiebreak in conn.execute(
            "SELECT award_year, category_id, winner_name, tiebreak FROM hma_winners")}

        awards: dict[tuple[int, str], Award] = {}
        for year, category_id, name in conn.execute("""
            SELECT award_year, category_id, nominee_name FROM hma_final_nominees
            WHERE (award_year, category_id) IN (SELECT award_year, category_id FROM hma_winners)
            ORDER BY award_year, category_id, nominee_name
        """):
            if category_id in NOT_ARTISTS:
                continue
            award = awards.setdefault((year, category_id), Award(year, category_id, *categories[category_id], []))
            key = (year, category_id, name)
            award.nominees.append(Nominee(name, tuple(artists[key]["credited"]), tuple(artists[key]["related"]),
                                          won=key in tiebreaks))
            award.tiebreak = award.tiebreak or tiebreaks.get(key)

        for year, category_id, *choices in conn.execute(
                "SELECT award_year, category_id, first_choice, second_choice, third_choice FROM hma_votes"):
            award = awards.get((year, category_id))
            if award is None:
                continue
            award.ballots += 1
            for place, choice in enumerate(choices):
                for nominee in award.nominees:
                    if nominee.name == choice:
                        nominee.places[place] += 1
    return list(awards.values())
