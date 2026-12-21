"""
All-time HallyU Music Awards stats, ready to paste into Discord.

    uv run python -m stats.hma_all_time [--places 5] [--own]

Reads the snapshot of the bot's databases, so take a new one first (`make db-snapshot`).

Members and sub-units count towards their group ("Yeji (Itzy)" is a nomination for Itzy, not Yeji), and an
artist without a group counts as themselves. With --own, every artist counts only for what names them.
Stats that need ballots cover 2021 on: 2020's weren't kept.
"""

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path

from stats.common.database import SNAPSHOT_DIR, Award, Nominee, SnapshotMissingError, load_awards
from stats.common.report import OUTPUT_DIR

FAMILIES = {"daesang": "Daesang", "bonsang": "Bonsang", "fun": "Fun"}
# Nominations needed for the win % lists, so one lucky win doesn't top them
MINIMUM_NOMINATIONS = {"daesang": 3, "bonsang": 4, "fun": 3}
DEFAULT_PLACES = 5
# A list may run past its places for a tie, but not further than this
MOST_LINES = 10

# How a tie on points was settled, from the furthest it went to the least. These head the closest wins.
PLACE_NAMES = ("1sts", "2nds", "3rds")
SHARED_AFTER_VOTE = "Tied on points, 1sts, 2nds, 3rds and a tiebreak vote: award shared"
SHARED = "Tied on points, 1sts, 2nds and 3rds: award shared"
VOTE = "Decided by a tiebreak vote"
OFF_BALLOT = "Tied on points"
DECIDED_BY = ("Tied on points: decided by 1sts", "Tied on points and 1sts: decided by 2nds",
              "Tied on points, 1sts and 2nds: decided by 3rds")
TIES = (SHARED_AFTER_VOTE, SHARED, VOTE, OFF_BALLOT, *reversed(DECIDED_BY))
# How hma_winners.tiebreak records those the ballots didn't settle ("Tiebreaker" is what /end-of-year-close saves)
STILL_TIED = "Shared: still tied after the tiebreaker"
VOTE_NOTES = ("Tiebreak vote", "Tiebreaker")


class Acts:
    """Who a nominee counts for in the rankings."""

    def __init__(self, awards: Iterable[Award], own: bool = False):
        self.own = own
        self.groups: dict[str, set[str]] = defaultdict(set)     # member or sub-unit -> their groups
        self.independent: set[str] = set()                      # nominated at least once without a group
        for nominee in (nominee for award in awards for nominee in award.nominees):
            if not nominee.related:
                self.independent.update(nominee.credited)
            elif len(nominee.credited) == 1:
                self.groups[nominee.credited[0]].update(nominee.related)

    def of(self, nominee: Nominee) -> set[str]:
        """
        The groups the nominee counts for, and the artists in it who aren't there as members of one. In a
        collaboration the data doesn't say who belongs to which group: "IU ft. Suga" is related to BTS, and
        since IU is nominated elsewhere without a group, it must be Suga's.
        """
        if self.own or not nominee.related:
            return set(nominee.credited)
        related = set(nominee.related)
        members = {act for act in nominee.credited if self.groups[act] & related}
        others = set(nominee.credited) - members
        if related - set().union(*(self.groups[act] for act in members)):
            others &= self.independent
        return related | others


def ranked(rows: Iterable[tuple[float, str]], places: int, show: Callable[[float], str] = str) -> list[str]:
    """
    "5 - IVE" lines, highest first, then by name. Everyone level with the last place is included, unless that
    makes the list too long: then those level at the end are only counted.
    """
    rows = sorted(rows, key=lambda row: (-row[0], row[1].casefold()))
    if len(rows) > places:
        last = rows[places - 1][0]
        above, level = [row for row in rows if row[0] > last], [row for row in rows if row[0] == last]
        rows = above + level
        if above and len(rows) > MOST_LINES:
            return [f"{show(value)} - {name}" for value, name in above] + [f"{show(last)} - {len(level)} tied"]
    return [f"{show(value)} - {name}" for value, name in rows] or ["None"]


def _percent(share: float) -> str:
    return f"{100 * share:.1f}%"


def _longest_streak(years: Iterable[int]) -> tuple[int, int, int]:
    """(length, first year, last year) of the longest run of consecutive years, the latest one on a tie."""
    best, start, previous = (0, 0, 0), 0, None
    for year in sorted(set(years)):
        if previous is None or year != previous + 1:
            start = year
        best = max(best, (year - start + 1, start, year))
        previous = year
    return best


class AllTime:
    """Counts everything once, then writes the sections."""

    def __init__(self, awards: list[Award], places: int = DEFAULT_PLACES, own: bool = False):
        self.awards = awards
        self.places = places
        self.nominations = {family: Counter() for family in FAMILIES}
        self.wins = {family: Counter() for family in FAMILIES}
        self.nominations_by_year: dict[tuple[str, int], int] = Counter()
        self.wins_by_year: dict[tuple[str, int], int] = Counter()
        self.awards_won: dict[str, set[str]] = defaultdict(set)
        self.second_places = Counter()
        self.lines: list[str] = []

        acts = Acts(awards, own)
        for award in awards:
            seconds = _second_places(award)
            for nominee in award.nominees:
                for act in acts.of(nominee):
                    self.nominations[award.family][act] += 1
                    self.nominations_by_year[(act, award.year)] += 1
                    if nominee.won:
                        self.wins[award.family][act] += 1
                        self.wins_by_year[(act, award.year)] += 1
                        self.awards_won[act].add(award.category_id)
                    if nominee in seconds:
                        self.second_places[act] += 1

    def _section(self, title: str, lines: list[str]):
        self.lines += [f"**{title}**", *lines, ""]

    def _counted(self, title: str, counts: dict[str, int]):
        self._section(title, ranked(((count, act) for act, count in counts.items()), self.places))

    def text(self) -> str:
        self.lines = []
        for family, name in FAMILIES.items():
            self._family(family, name)
        self._overall()
        self._races()
        return "\n".join(self.lines).rstrip() + "\n"

    def _family(self, family: str, name: str):
        nominations, wins = self.nominations[family], self.wins[family]
        self._counted(f"Most {name} Nominations", nominations)
        self._counted(f"Most {name} Wins", wins)

        nominees = [nominee for award in self.awards if award.family == family for nominee in award.nominees]
        average = sum(nominee.won for nominee in nominees) / len(nominees) if nominees else 0
        minimum = MINIMUM_NOMINATIONS[family]
        rates = [(wins[act] / count, f"{act} ({wins[act]} of {count})") for act, count in nominations.items()
                 if count >= minimum and wins[act]]
        self._section(f"Highest {name} Win %, minimum {minimum} nominations (Avg. {_percent(average)})",
                      ranked(rates, self.places, _percent))
        self._section(f"Highest Share of Ballots, {name} Winners",
                      ranked(self._ballot_shares(won=True, family=family), self.places, _percent))

    def _ballot_shares(self, won: bool, family: str | None = None) -> list[tuple[float, str]]:
        """How many of an award's ballots had the nominee in their top 3."""
        return [(sum(nominee.places) / award.ballots,
                 f"{nominee.name}, {award.year} {award.name} ({sum(nominee.places)} of {award.ballots})")
                for award in self.awards if award.ballots and family in (None, award.family)
                for nominee in award.nominees if nominee.won == won]

    def _overall(self):
        overall = Counter()
        for wins in self.wins.values():
            overall.update(wins)
        split = {act: " + ".join(str(self.wins[family][act]) for family in FAMILIES) for act in overall}
        self._section(f"Most Overall Wins ({' + '.join(FAMILIES.values())})",
                      ranked(((count, f"{act} ({split[act]})") for act, count in overall.items()), self.places))

        nominations = Counter()
        for counts in self.nominations.values():
            nominations.update(counts)
        self._counted("Most Nominations Without a Win",
                      {act: count for act, count in nominations.items() if not overall[act]})
        self._counted("Most Different Awards Won", {act: len(won) for act, won in self.awards_won.items()})
        for what, by_year in (("Win", self.wins_by_year), ("Nomination", self.nominations_by_year)):
            self._counted(f"Most {what}s in One Year", {f"{act} ({year})": n for (act, year), n in by_year.items()})
        years = defaultdict(list)
        for act, year in self.wins_by_year:
            years[act].append(year)
        streaks = {act: _longest_streak(found) for act, found in years.items()}
        self._counted("Most Consecutive Years With a Win",
                      {f"{act} ({first}-{last})": length for act, (length, first, last) in streaks.items()
                       if length > 1})

    def _races(self):
        """The stats that need ballots."""
        self._counted("Most 2nd Place Finishes", self.second_places)

        margins = [(award, _margin(award)) for award in self.awards if award.ballots and _second_places(award)]
        by_one = sum(margin == 1 and len(award.winners) == 1 for award, margin in margins)
        self._section("Closest Wins, Tied on Points", _tie_lines(self.awards) + [
            f"{by_one} more {'award was' if by_one == 1 else 'awards were'} won by a single point"])
        self._section("Largest Winning Margins", ranked(
            ((margin, f"{_names(award.winners)}, {award.year} {award.name} "
              f"({award.winners[0].points} to {award.winners[0].points - margin})") for award, margin in margins),
            self.places, lambda margin: f"{margin} {'point' if margin == 1 else 'points'}"))
        self._section("Highest Share of Ballots Without Winning",
                      ranked(self._ballot_shares(won=False), self.places, _percent))


def _names(nominees: list[Nominee]) -> str:
    return " / ".join(nominee.name for nominee in nominees)


def _second_places(award: Award) -> list[Nominee]:
    """The best of the nominees that didn't win (several when level on every count). None without ballots."""
    others = [nominee for nominee in award.nominees if not nominee.won and nominee.points]
    best = max((nominee.standing for nominee in others), default=None)
    return [nominee for nominee in others if nominee.standing == best]


def _margin(award: Award) -> int:
    """Points between the winner and 2nd place. Below 0 when the official winner isn't the one on the ballots."""
    return min(winner.points for winner in award.winners) - _second_places(award)[0].points


def _tie_lines(awards: Iterable[Award]) -> list[str]:
    """Every award that was tied on points, under a heading for how far the tie went, the furthest first."""
    groups: dict[str, list[str]] = {heading: [] for heading in TIES}
    for award in awards:
        level = [nominee for nominee in award.nominees if nominee.points == award.winners[0].points]
        if award.ballots and len(level) > 1:
            heading, line = _describe_tie(award, level)
            groups[heading].append(f"{award.year} {award.name}: {line}")
    lines = []
    for heading, ties in groups.items():
        if ties:
            lines += [f"__{heading}__", *ties, ""]
    return lines or ["None"]


def _describe_tie(award: Award, level: list[Nominee]) -> tuple[str, str]:
    """(its heading in TIES, who won over whom and by what) for an award whose `level` nominees tied on points."""
    note = award.tiebreak or ""
    if len(award.winners) > 1:
        return SHARED_AFTER_VOTE if note == STILL_TIED else SHARED, _names(award.winners)

    winner = award.winners[0]
    rivals = [nominee for nominee in level if not nominee.won]
    line = f"{winner.name} over {_names(rivals)}"
    closest = max(rivals, key=lambda nominee: nominee.places)
    if note not in VOTE_NOTES and winner.places > closest.places:
        place = next(i for i, (won, lost) in enumerate(zip(winner.places, closest.places)) if won != lost)
        return DECIDED_BY[place], f"{line} ({winner.places[place]} to {closest.places[place]})"

    # The ballots didn't pick this winner, so say what everyone in the tie was level on
    same = ["points"]
    for name, counts in zip(PLACE_NAMES, zip(*(nominee.places for nominee in level))):
        if len(set(counts)) > 1:
            break
        same.append(name)
    size = f"{len(level)}-way tie" if len(level) > 2 else "tied"
    return VOTE if note in VOTE_NOTES else OFF_BALLOT, f"{line} ({size} on {_listed(same)})"


def _listed(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="All-time HMA stats from the database snapshot.")
    parser.add_argument("--places", type=int, default=DEFAULT_PLACES,
                        help="how many places each list shows (default 5)")
    parser.add_argument("--own", action="store_true",
                        help="count artists only for what names them, not groups for their members' nominations")
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT_DIR, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        awards = load_awards(args.snapshot)
    except SnapshotMissingError as ex:
        print(ex, file=sys.stderr)
        return 1

    text = AllTime(awards, args.places, args.own).text()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    latest = max(award.year for award in awards)
    path = OUTPUT_DIR / f"hma_all_time_{latest}{'_own' if args.own else ''}.md"
    path.write_text(text, encoding="utf-8")
    print(text)
    print(f"[Saved to {path}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
