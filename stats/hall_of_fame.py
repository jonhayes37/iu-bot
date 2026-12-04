"""
Ranks the HallyU Hall of Fame nominations from /export-end-of-year-nominations (hall_of_fame_<year>.txt).

    uv run python -m stats.hall_of_fame stats/data/hhof/hall_of_fame_2026.txt

Each nominee is counted once per member who nominated it, with names matched as in the other reports
(case, spacing, punctuation, nicknames). A line can hold several nominees separated by commas. Nominees
with 2 or more nominations are ranked; those with one are listed separately, A to Z. Data notes list the
spellings counted as one, names that look alike, and anyone already inducted (from the bot's schema).
"""

import argparse
import contextlib
import difflib
import itertools
import re
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

from stats.common.normalize import Names, artist_key
from stats.common.report import OUTPUT_DIR, Report, write_report
from stats.common.tally import competition_ranks

HEADER = re.compile(r"^---\s*(.+?)\s*---$")
# Several nominees on one line, e.g. "MEOVV, tripleS, BABYMONSTER"
LIST_SEPARATOR = re.compile(r"\s*[,;]\s*")
# A list marker someone typed before a name: "1.", "2)", "-", "•"
LIST_MARKER = re.compile(r"^(?:\d+[.)]|[-•*])\s*")
NEAR_MATCH_RATIO = 0.8
SCHEMA = Path(__file__).resolve().parent.parent / "iu" / "db" / "schema" / "hall_of_fame.sql"


class HallOfFameFileError(ValueError):
    """The file isn't laid out like the hall_of_fame export. The message lists every problem found."""


@dataclass(frozen=True)
class Nominee:
    """A nominee as the report shows it, with how many members nominated it."""
    name: str
    members: int


def parse_nominations(text: str) -> dict[str, list[str]]:
    """Each member's nominees, in the order they typed them. Raises HallOfFameFileError on a stray line."""
    nominations: dict[str, list[str]] = {}
    problems = []
    member = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if match := HEADER.match(line):
            member = match.group(1)
            if member in nominations:
                problems.append(f"line {number}: {member} appears twice")
            nominations.setdefault(member, [])
        elif member is None:
            problems.append(f"line {number}: a nomination before any '--- member ---' header: {line}")
        else:
            names = (LIST_MARKER.sub("", part).strip() for part in LIST_SEPARATOR.split(line))
            nominations[member] += [name for name in names if name]
    if problems:
        raise HallOfFameFileError("the file isn't laid out like the hall_of_fame export:\n" + "\n".join(problems))
    return nominations


class Tally:
    """Everyone's nominations, counted once per member."""

    def __init__(self, nominations: dict[str, list[str]]):
        self.members = len(nominations)
        self.names = Names()
        self.by_key: dict[str, set[str]] = {}
        self.repeats: list[tuple[str, str]] = []  # (member, nominee) nominated twice by one member
        for member, nominees in nominations.items():
            for nominee in nominees:
                key = artist_key(nominee) or nominee.casefold()
                voters = self.by_key.setdefault(key, set())
                if member in voters:
                    self.repeats.append((member, nominee))
                voters.add(member)
                self.names.add(key, nominee)

    def nominees(self) -> list[Nominee]:
        """Most nominations first, then A-Z."""
        found = [Nominee(self.names[key], len(members)) for key, members in self.by_key.items()]
        return sorted(found, key=lambda n: (-n.members, n.name.casefold()))

    def ranked(self) -> list[Nominee]:
        return [n for n in self.nominees() if n.members >= 2]

    def singles(self) -> list[Nominee]:
        return [n for n in self.nominees() if n.members == 1]

    def near_matches(self) -> list[tuple[str, str]]:
        """Different nominees that might be one typed two ways: alike, or one name inside the other."""
        pairs = []
        for a, b in itertools.combinations(sorted(self.by_key), 2):
            inside = min(len(a), len(b)) >= 3 and (a in b or b in a)
            if inside or difflib.SequenceMatcher(None, a, b).ratio() >= NEAR_MATCH_RATIO:
                pairs.append((self.names[a], self.names[b]))
        return pairs

    def already_inducted(self, inductees: dict[str, str]) -> list[tuple[str, str]]:
        """(nominee, what they're in as) for each nominee already in the Hall of Fame or a lifetime achiever."""
        return sorted((self.names[key], inductees[key]) for key in self.by_key if key in inductees)


def load_inductees(schema: Path = SCHEMA) -> dict[str, str]:
    """Everyone the bot's schema seeds as inducted, by matching key, e.g. {"bts": "Hall of Fame 2020"}."""
    if not schema.exists():
        return {}
    with contextlib.closing(sqlite3.connect(":memory:")) as db:
        db.executescript(schema.read_text(encoding="utf-8"))
        rows = [(name, f"Hall of Fame {year}") for name, year in db.execute(
            "SELECT name, year_inducted FROM hall_of_famers")]
        rows += [(name, f"Lifetime Achievement {year}") for name, year in db.execute(
            "SELECT name, year_inducted FROM lifetime_achievers")]
    inductees: dict[str, str] = {}
    for name, label in rows:
        key = artist_key(name)
        inductees[key] = f"{inductees[key]}, {label}" if key in inductees else label
    return inductees


def build_report(path: Path, inductees: dict[str, str] | None = None) -> Report:
    tally = Tally(parse_nominations(path.read_text(encoding="utf-8")))
    inductees = load_inductees() if inductees is None else inductees
    year = match.group() if (match := re.search(r"20\d\d", path.name)) else ""
    ranked, singles = tally.ranked(), tally.singles()
    report = Report(" ".join(f"HallyU Hall of Fame {year} nominations".split()),
                    f"{tally.members} members nominated {len(tally.by_key)} different nominees: "
                    f"{len(ranked)} by 2+ members, {len(singles)} by one member.",
                    "Each nominee counts once per member.")

    report.section(f"Nominated by 2+ members ({len(ranked)})")
    report.table(["Rank", "Nominee", "Members"],
                 [[rank, n.name, n.members] for rank, n in competition_ranks(ranked, lambda n: n.members)])

    report.section(f"Nominated by one member ({len(singles)}), A-Z")
    for nominee in sorted(singles, key=lambda n: n.name.casefold()):
        report.line(f"  - {nominee.name}")
    if not singles:
        report.line("(none)")

    report.section("Data notes", "Check these before setting the nominees.")
    _note_list(report, "Already inducted:",
               [f"{name} ({where})" for name, where in tally.already_inducted(inductees)])
    _note_list(report, "Counted as one nominee (spellings seen, most common first):",
               [" / ".join(spellings) for _, spellings in tally.names.merged()])
    _note_list(report, "Counted separately but alike (merge by hand if they're the same):",
               [f"{a}  <>  {b}" for a, b in tally.near_matches()])
    _note_list(report, "Nominated more than once by the same member (counted once):",
               [f"{nominee} ({member})" for member, nominee in tally.repeats])
    return report


def _note_list(report: Report, title: str, items: list[str]):
    report.line()
    report.line(title)
    for item in items:
        report.line(f"  - {item}")
    if not items:
        report.line("(none)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", type=Path, help="the hall_of_fame_<year>.txt /export-end-of-year-nominations made")
    parser.add_argument("--out-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args(argv)
    try:
        report = build_report(args.path)
    except (HallOfFameFileError, FileNotFoundError) as ex:
        print(f"Error: {ex}", file=sys.stderr)
        return 1
    write_report(report, f"{args.path.stem}_tally", args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
