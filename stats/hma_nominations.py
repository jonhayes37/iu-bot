"""
Tallies the HMA nominations from /hma-nomination-export, to help choose each category's nominees.

    uv run python -m stats.hma_nominations stats/data/hma/2026_hma_nominations.txt

Each nominee is counted once per member who nominated it, with the spellings matched as in the other
reports (case, spacing, punctuation, "feat." credits, nicknames), and "IVE - Bang Bang", "IVE // Bang Bang"
and "IVE Bang Bang" counted as the same entry. Links are left out of the names; in the cover categories,
two nominations linking the same YouTube video count as one nominee however they were named. Nominees with
2 or more nominations are ranked against the category's aim; nominees with one nomination are listed
separately, since a ranking says nothing about them, and the report says how many spots they have to fill.
"""

import argparse
import difflib
import itertools
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from stats.common.normalize import Names, artist_key, song_key
from stats.common.report import OUTPUT_DIR, Report, write_report
from stats.common.tally import competition_ranks

FAMILY_LINE = re.compile(r"^█+\s*(.+?)\s*█+$")
CATEGORY_LINE = re.compile(r"^###\s*(.+?)\s*###$")
NOMINATION_LINE = re.compile(r"^- (.*) \(Submitted by ID: (\d+)\)$")
# Between an artist and a song: a dash with spaces around it (so "i-dle" stays whole) or "//"
SEPARATOR = re.compile(r"\s+[-–—]\s+|\s*//\s*")
# Two different nominees whose keys are at least this alike are listed for a check
NEAR_MATCH_RATIO = 0.8
# A YouTube link's video ID. Copied from YT_REGEX in iu/services/youtube.py (stats/ doesn't import the bot):
# keep the two in step.
YT_REGEX = re.compile(
    r'(?:https?:\/\/)?(?:www\.)?(?:youtube\.com\/(?:[^\/\n\s]+\/\S+\/|'
    r'(?:v|e(?:mbed)?)\/|\S*?[?&]v=)|youtu\.be\/)([a-zA-Z0-9_-]{11})'
)
# A link as typed in a nomination, with any brackets around it
LINK = re.compile(r"\s*\(?\s*https?://[^\s)]+\s*\)?")
# A dash or "//" left at the end once the link is gone, e.g. "KickFlip – Ceremony – https://..."
TRAILING_SEPARATOR = re.compile(r"\s*(?:[-–—]|//)\s*$")


@dataclass(frozen=True)
class Target:
    """How many nominees a category wants: at least `minimum`, ideally `aim`."""
    minimum: int
    aim: int


TARGETS = {"daesang": Target(13, 15), "bonsang": Target(7, 10), "fun": Target(7, 10)}
DEFAULT_TARGET = Target(7, 10)
FAMILY_ORDER = ["daesang", "bonsang", "fun"]


class ExportFileError(ValueError):
    """The file isn't laid out like /hma-nomination-export's. The message lists every problem found."""


@dataclass(frozen=True)
class Nomination:
    """One line of the export."""
    family: str
    category: str
    user_id: int
    text: str


def parse_export(text: str) -> list[Nomination]:
    """Every nomination in the file, in order. Raises ExportFileError listing every line it can't read."""
    nominations, problems = [], []
    family, category = None, None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("🏆") or set(line) <= {"=", "-"}:
            continue
        if match := FAMILY_LINE.match(line):
            family, category = match.group(1).title(), None
        elif match := CATEGORY_LINE.match(line):
            category = match.group(1)
            if family is None:
                problems.append(f"line {number}: category {category!r} comes before any award family")
        elif match := NOMINATION_LINE.match(line):
            if category is None or family is None:
                problems.append(f"line {number}: a nomination before any category: {line}")
            else:
                nominations.append(Nomination(family, category, int(match.group(2)), match.group(1).strip()))
        else:
            problems.append(f"line {number}: not understood: {line}")
    if problems:
        raise ExportFileError("the file isn't laid out like /hma-nomination-export's:\n" + "\n".join(problems))
    return nominations


def video_id(text: str) -> str | None:
    """The YouTube video a nomination links to, if any."""
    match = YT_REGEX.search(text)
    return match.group(1) if match else None


def without_links(text: str) -> str:
    """The nomination without its links, or a dash or brackets left around them."""
    return TRAILING_SEPARATOR.sub("", LINK.sub("", text)).strip()


def nominee_key(text: str) -> str:
    """The same for every way of typing one nominee: "IVE - Bang Bang", "ive // bang bang", "IVE Bang Bang"."""
    parts = SEPARATOR.split(without_links(text), maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return artist_key(parts[0]) + song_key(parts[1])
    return artist_key(without_links(text))


@dataclass
class Nominee:
    """A nominee as the report shows it, with how many members nominated it."""
    name: str
    members: int


@dataclass
class Category:
    """One category's nominations, counted."""
    family: str
    name: str
    nominators: set[int] = field(default_factory=set)
    by_key: dict[str, set[int]] = field(default_factory=lambda: defaultdict(set))
    names: Names = field(default_factory=Names)
    repeats: list[str] = field(default_factory=list)  # the same member nominating the same thing again
    videos: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))  # key -> video IDs linked
    _key_of_video: dict[str, str] = field(default_factory=dict)

    @property
    def is_cover(self) -> bool:
        """A cover category, where the video is the nominee, so two links to one video are one nominee."""
        return "cover" in self.name.casefold()

    def add(self, nomination: Nomination):
        text = without_links(nomination.text) or nomination.text
        key = nominee_key(nomination.text) or text.casefold()
        video = video_id(nomination.text)
        if video and self.is_cover:
            key = self._key_of_video.setdefault(video, key)
        if video:
            self.videos[key].add(video)
        if nomination.user_id in self.by_key[key]:
            self.repeats.append(text)
        self.by_key[key].add(nomination.user_id)
        self.nominators.add(nomination.user_id)
        self.names.add(key, text)

    def mixed_videos(self) -> list[tuple[str, list[str]]]:
        """Nominees counted as one but linked to different videos: (name, video URLs)."""
        return [(self.names[key], [f"https://youtu.be/{v}" for v in sorted(ids)])
                for key, ids in self.videos.items() if len(ids) > 1]

    @property
    def target(self) -> Target:
        return TARGETS.get(self.family.casefold(), DEFAULT_TARGET)

    def nominees(self) -> list[Nominee]:
        """Most nominations first, then A-Z."""
        found = [Nominee(self.names[key], len(users)) for key, users in self.by_key.items()]
        return sorted(found, key=lambda n: (-n.members, n.name.casefold()))

    def ranked(self) -> list[Nominee]:
        return [n for n in self.nominees() if n.members >= 2]

    def singles(self) -> list[Nominee]:
        return [n for n in self.nominees() if n.members == 1]

    def near_matches(self) -> list[tuple[str, str]]:
        """Pairs of different nominees that might be the same one typed differently."""
        pairs = []
        for a, b in itertools.combinations(sorted(self.by_key), 2):
            if difflib.SequenceMatcher(None, a, b).ratio() >= NEAR_MATCH_RATIO:
                pairs.append((self.names[a], self.names[b]))
        return pairs


def tally(nominations: list[Nomination]) -> list[Category]:
    """The categories, Daesang first, then Bonsang, then Fun, each in the export's order."""
    categories: dict[tuple[str, str], Category] = {}
    for nomination in nominations:
        key = (nomination.family, nomination.category)
        if key not in categories:
            categories[key] = Category(nomination.family, nomination.category)
        categories[key].add(nomination)

    def family_rank(family: str) -> int:
        name = family.casefold()
        return FAMILY_ORDER.index(name) if name in FAMILY_ORDER else len(FAMILY_ORDER)

    order = list(categories)
    return sorted(categories.values(), key=lambda c: (family_rank(c.family), order.index((c.family, c.name))))


def status(category: Category) -> tuple[str, str]:
    """A short status for the summary table, and the sentence that explains it."""
    target, ranked, singles = category.target, category.ranked(), category.singles()
    total = len(ranked) + len(singles)
    if total < target.minimum:
        return (f"short by {target.minimum - total}",
                f"❌ Only {total} different nominees in all, below the minimum of {target.minimum}. "
                f"Every one of them makes it, and {target.minimum - total} more are needed from elsewhere.")
    if len(ranked) >= target.aim:
        tie = ranked[target.aim - 1].members == (ranked[target.aim].members if len(ranked) > target.aim else 0)
        if tie:
            return ("ranked, tie at cut",
                    f"⚠️ The ranking fills all {target.aim} spots, but the cut falls inside a tie "
                    f"at {ranked[target.aim - 1].members} nominations.")
        return "ranked", f"✅ The ranking fills all {target.aim} spots."
    if not ranked:
        return (f"pick {min(target.aim, total)} of {len(singles)} singles",
                f"⚠️ No nominee was nominated by more than one member, so there is no ranking: pick "
                f"{min(target.aim, total)} of the {len(singles)} single nominations.")
    goal = min(target.aim, total)
    needed = goal - len(ranked)
    which = "all" if needed == len(singles) else f"{needed}"
    return (f"pick {needed} of {len(singles)} singles",
            f"⚠️ Only {len(ranked)} nominees have 2+ nominations. To reach {goal}, pick {which} of the "
            f"{len(singles)} single nominations.")


def _ranked_rows(category: Category) -> list[list[object]]:
    """The 2+ table, with a divider where the aim is reached."""
    aim = category.target.aim
    rows: list[list[object]] = []
    for position, (rank, nominee) in enumerate(competition_ranks(category.ranked(), lambda n: n.members), 1):
        rows.append([rank, nominee.name, nominee.members])
        if aim == position < len(category.ranked()):
            rows.append([f"── aim of {aim} reached ──"])
    return rows


def build_report(path: Path) -> Report:
    categories = tally(parse_export(path.read_text(encoding="utf-8")))
    year = match.group() if (match := re.search(r"20\d\d", path.name)) else ""
    members = len(set().union(*(c.nominators for c in categories))) if categories else 0
    report = Report(f"HMA {year} nominations tally".replace("  ", " "),
                    f"{len(categories)} categories, nominations from {members} members.",
                    "Each nominee counts once per member. \"2+\" = nominees nominated by two or more members; "
                    "\"singles\" = nominated by one member, so not ranked.")

    report.section("Summary")
    report.table(["Category", "Family", "Members", "Nominees", "2+", "Singles", "Aim", "Status"],
                 [[c.name, c.family, len(c.nominators), len(c.by_key), len(c.ranked()), len(c.singles()),
                   f"{c.target.aim} (min {c.target.minimum})", status(c)[0]] for c in categories])

    for category in categories:
        report.section(f"{category.name} ({category.family})",
                       f"{len(category.nominators)} members, {len(category.by_key)} different nominees.",
                       status(category)[1])
        report.line()
        report.line(f"Nominated by 2+ members ({len(category.ranked())}):")
        report.table(["Rank", "Nominee", "Members"], _ranked_rows(category))
        report.line()
        report.line(f"Nominated by one member ({len(category.singles())}), A-Z:")
        for nominee in category.singles():
            report.line(f"  - {nominee.name}")
        if not category.singles():
            report.line("(none)")

    _data_notes(report, categories)
    return report


def _data_notes(report: Report, categories: list[Category]):
    report.section("Data notes", "Check these before setting the nominees.")
    merged = [(c.name, spellings) for c in categories for _, spellings in c.names.merged()]
    report.line()
    report.line("Counted as one nominee (spellings seen, most common first):")
    for name, spellings in merged:
        report.line(f"  - {name}: {' / '.join(spellings)}")
    if not merged:
        report.line("(none)")

    near = [(c.name, a, b) for c in categories for a, b in c.near_matches()]
    report.line()
    report.line("Counted separately but alike (merge by hand if they're the same):")
    for name, a, b in near:
        report.line(f"  - {name}: {a}  <>  {b}")
    if not near:
        report.line("(none)")

    mixed = [(c.name, name, urls) for c in categories for name, urls in c.mixed_videos()]
    report.line()
    report.line("Counted as one nominee but linked to different videos (check which one to use):")
    for category, name, urls in mixed:
        report.line(f"  - {category}: {name}: {', '.join(urls)}")
    if not mixed:
        report.line("(none)")

    repeats = [(c.name, text, count) for c in categories for text, count in Counter(c.repeats).items()]
    report.line()
    report.line("Nominated more than once by the same member (counted once):")
    for name, text, count in repeats:
        report.line(f"  - {name}: {text} ({count + 1} times)")
    if not repeats:
        report.line("(none)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", type=Path, help="the file /hma-nomination-export made")
    parser.add_argument("--out-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args(argv)
    try:
        report = build_report(args.path)
    except (ExportFileError, FileNotFoundError) as ex:
        print(f"Error: {ex}", file=sys.stderr)
        return 1
    write_report(report, f"{args.path.stem}_tally", args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
