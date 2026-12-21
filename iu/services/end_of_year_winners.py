"""
Turns the final ballots into the official results: the winner of each HMA, and the year's Hall of Famers.

Everything here leaves alone what is already recorded, so it can run again for the same year: after a tie
has been settled, or when some of the winners were added by hand.
"""

from dataclasses import dataclass

from db.hall_of_fame import add_hall_of_famer, get_hall_of_famers, get_hof_ballots
from db.hmas import Win, get_active_hma_categories, get_hma_ballots, get_hma_winners, save_hma_winners
from db.top_songs import get_artist_spellings
from utils.ballots import Placing, count_ballots, how_decided, rank_tallies, tied_for_first
from utils.songs import artist_key, credited_artists

# How many are inducted into the Hall of Fame each year
HALL_OF_FAME_CLASS_SIZE = 3

SUB_UNIT_CATEGORY = "best_subunit"


@dataclass(frozen=True)
class Tie:
    """Nominees level on every count. `places` is how many of them can win (an HMA can be shared by them all)."""
    title: str
    names: tuple[str, ...]
    places: int
    category_id: str | None = None          # None for the Hall of Fame


@dataclass(frozen=True)
class Outcome:
    """What record_winners saved, and the ties it can't settle."""
    wins: list[Win]
    inductees: list[str]
    ties: list[Tie]


def _win(category_id: str, winner: str, tiebreak: str | None, spellings: dict[str, str]) -> Win:
    """The win, with its artists spelled as in the Top 25 lists so they can be counted together."""
    names = credited_artists(winner, is_sub_unit=category_id == SUB_UNIT_CATEGORY)
    return Win(category_id, winner, tuple(spellings.get(artist_key(name), name) for name in names), tiebreak)


def record_winners(year: int) -> Outcome:
    """Saves every winner the ballots decide, and returns them with the ties somebody has to settle."""
    wins, ties = _hma_results(year)
    saved = save_hma_winners(year, wins)
    inductees, hall_of_fame_tie = _induct(year)
    return Outcome(saved, inductees, ([hall_of_fame_tie] if hall_of_fame_tie else []) + ties)


def _hma_results(year: int) -> tuple[list[Win], list[Tie]]:
    ballots = get_hma_ballots(year)
    decided = {win.category_id for win in get_hma_winners(year)}
    spellings = get_artist_spellings()
    wins, ties = [], []
    for category in get_active_hma_categories():
        category_id = category['category_id']
        if category_id in decided or category_id not in ballots:
            continue
        placings = rank_tallies(count_ballots(ballots[category_id]))
        tied = tied_for_first(placings)
        if tied:
            ties.append(Tie(category['name'], tuple(tied), len(tied), category_id))
        else:
            wins.append(_win(category_id, placings[0].tally.nominee, how_decided(placings), spellings))
    return wins, ties


def _induct(year: int) -> tuple[list[str], Tie | None]:
    """Inducts the top of the Hall of Fame ballot, unless this year's class is already full."""
    this_year = {inductee.name.casefold() for inductee in get_hall_of_famers() if inductee.year_inducted == year}
    if len(this_year) >= HALL_OF_FAME_CLASS_SIZE:
        return [], None

    certain, tied, places = _hall_of_fame_class(rank_tallies(count_ballots(get_hof_ballots(year))))
    inducted = [name for name in certain if add_hall_of_famer(name, year)]
    # Someone in the tie may have been inducted by hand already
    places -= sum(name.casefold() in this_year for name in tied)
    if places <= 0:
        return inducted, None
    waiting = tuple(name for name in tied if name.casefold() not in this_year)
    return inducted, Tie("HallyU Hall of Fame", waiting, places)


def _hall_of_fame_class(placings: list[Placing]) -> tuple[list[str], list[str], int]:
    """(who is certainly in, who is level for the last places, how many places that leaves)."""
    certain = []
    for rank in sorted({placing.rank for placing in placings}):
        level = [placing.tally.nominee for placing in placings if placing.rank == rank]
        places = HALL_OF_FAME_CLASS_SIZE - len(certain)
        if len(level) > places:
            return certain, level if places else [], places
        certain += level
    return certain, [], 0


def settle_tie(year: int, tie: Tie, chosen: list[str]) -> bool:
    """Records who won a tie. False if somebody had already recorded it."""
    if tie.category_id is None:
        inducted = [name for name in chosen if add_hall_of_famer(name, year)]
        return bool(inducted)
    how = "Shared: tied on every count" if len(chosen) > 1 else "Tiebreaker"
    spellings = get_artist_spellings()
    return bool(save_hma_winners(year, [_win(tie.category_id, name, how, spellings) for name in chosen]))


def winners_text(year: int) -> str:
    """The year's recorded winners as a text file, with who each win counts for. Empty if there are none."""
    names = {category['category_id']: category['name'] for category in get_active_hma_categories()}
    inductees = [inductee.name for inductee in get_hall_of_famers() if inductee.year_inducted == year]
    lines = [f"{names.get(win.category_id, win.category_id)}: {win.winner}"
             + (f"  [counts for: {', '.join(win.artists)}]" if win.artists else "")
             + (f"  ({win.tiebreak})" if win.tiebreak else "")
             for win in get_hma_winners(year)]
    if inductees:
        lines.insert(0, f"HallyU Hall of Fame: {', '.join(inductees)}")
    return "\n".join(lines)
