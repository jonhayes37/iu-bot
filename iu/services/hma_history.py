"""
Past HMA results, as the text of the public look-back commands (commands/hma_history.py).

Only awards with a recorded winner exist here, and winners are recorded by /end-of-year-close, so nothing
shows while voting is open. A win counts for the artists the nominee names and for the groups in its brackets.
"""

from collections import Counter
from collections.abc import Iterable

from discord.utils import escape_markdown

from db.hmas import PastWin, get_hma_ballots, get_hma_final_nominees, get_nominee_credits
from utils.ballots import Tally, count_ballots
from utils.songs import artist_key

# How hma_winners.tiebreak records a tie that needed another vote
TIEBREAKER_NOTES = ("Tiebreak vote", "Tiebreaker")
PLACE_NAMES = ("1st", "2nd", "3rd")


def years_of(wins: Iterable[PastWin]) -> list[int]:
    """The years the wins are from, newest first."""
    return sorted({win.year for win in wins}, reverse=True)


def matching_awards(wins: list[PastWin], typed: str) -> list[tuple[str, str]]:
    """(ID, name) of every award ever given whose name or ID contains what was typed, Daesangs first."""
    typed = typed.strip().casefold()
    awards = {win.category_id: win.award for win in sorted(wins, key=_award_order)}
    return [(category_id, name) for category_id, name in awards.items()
            if typed in name.casefold() or typed in category_id]


def find_award(wins: list[PastWin], value: str) -> str | None:
    """The ID of the award with that ID or name (ignoring case and spaces at either end)."""
    value = value.strip().casefold()
    return next((win.category_id for win in wins if value in (win.category_id, win.award.casefold())), None)


def matching_artists(wins: list[PastWin], typed: str) -> list[str]:
    """The artists with a win whose name contains what was typed (or is another name for it), most wins first."""
    counts = Counter(artist for win in wins for artist in _counts_for(win))
    typed, key = typed.strip().casefold(), artist_key(typed.strip())
    return [name for name, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0].casefold()))
            if typed in name.casefold() or key == artist_key(name)]


def find_artist(wins: list[PastWin], value: str) -> str | None:
    """
    The artist as the results spell them, or None if they were never a finalist. An exact match comes first
    (two artists can differ only in capitals), then any spelling or nickname, taking whoever has the most wins.
    """
    value = value.strip()
    names = matching_artists(wins, "")
    names += [name for credit in get_nominee_credits()
              for name in (*credit.artists.credited, *credit.artists.related)]
    if value in names:
        return value
    return next((name for name in names if artist_key(name) == artist_key(value)), None)


def _counts_for(win: PastWin) -> set[str]:
    return {*win.artists.credited, *win.artists.related}


def _award_order(win: PastWin) -> tuple[int, str]:
    return win.family_order, win.award.casefold()


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _by_award(wins: Iterable[PastWin]) -> list[tuple[PastWin, str]]:
    """(a win, all its winners) for each award in each year. A shared award has several winners."""
    shared: dict[tuple[int, str], list[PastWin]] = {}
    for win in wins:
        shared.setdefault((win.year, win.category_id), []).append(win)
    return [(found[0], " / ".join(escape_markdown(win.winner) for win in found)) for found in shared.values()]


def award_results(wins: list[PastWin], category_id: str, year: int) -> list[str]:
    """
    Every nominee for one award in one year after their points, the winner first. The points are in code
    formatting so they line up in a column.
    """
    won = [win for win in wins if (win.category_id, win.year) == (category_id, year)]
    winners = [win.winner for win in won]
    others = [name for name in get_hma_final_nominees(year, category_id) if name not in winners]
    ballots = get_hma_ballots(year).get(category_id)
    if not ballots:
        return [*(f"🏆 **{escape_markdown(name)}**" for name in winners),
                *(f"• {escape_markdown(name)}" for name in others),
                "", f"*The {year} ballots weren't kept, so there are no points to show.*"]

    tallies = {tally.nominee: tally for tally in count_ballots(ballots)}
    winning = [tallies.get(name, Tally(name)) for name in winners]
    rest = sorted((tallies.get(name, Tally(name)) for name in others),
                  key=lambda tally: ([-count for count in tally.standing], tally.nominee.casefold()))
    width = len(str(max(tally.points for tally in winning + rest)))
    lines = [f"{_points(tally, width)} 🏆 **{escape_markdown(tally.nominee)}**" for tally in winning]
    lines += [f"{_points(tally, width)} {escape_markdown(tally.nominee)}" for tally in rest]
    tie = _tie_note(winning, rest, won[0].tiebreak)
    return lines + (["", f"*{tie}*"] if tie else [])


def _points(tally: Tally, width: int) -> str:
    """The points as `[21 pts]`, padded to the same length for every nominee."""
    return f"`[{tally.points:>{width}} {'pt ' if tally.points == 1 else 'pts'}]`"


def _tie_note(winning: list[Tally], rest: list[Tally], recorded: str | None) -> str | None:
    """That the winner was tied on points, and what settled it when the ballots or another vote did."""
    if len(winning) > 1:
        return "Tied, so the award was shared."
    level = [tally for tally in rest if tally.points == winning[0].points]
    if not level:
        return None
    if recorded in TIEBREAKER_NOTES:
        return "Tied on points, decided by a tiebreaker."
    closest = max(tally.counts for tally in level)
    if winning[0].counts > closest:
        place = next(i for i, (won, lost) in enumerate(zip(winning[0].counts, closest)) if won != lost)
        return (f"Tied on points, decided by most {PLACE_NAMES[place]} choices "
                f"({winning[0].counts[place]} to {closest[place]}).")
    return "Tied on points."


def year_winners(wins: list[PastWin], year: int) -> list[str]:
    """Every award's winner in one year, under its family."""
    lines, family = [], None
    for win, winners in _by_award(sorted((win for win in wins if win.year == year), key=_award_order)):
        if win.family != family:
            lines += ([""] if lines else []) + [f"__**{win.family}**__"]
            family = win.family
        lines.append(f"**{win.award}**: {winners}")
    return lines


def award_history(wins: list[PastWin], category_id: str) -> list[str]:
    """Who won one award each year, newest first."""
    given = sorted((win for win in wins if win.category_id == category_id), key=lambda win: -win.year)
    return [f"**{win.year}**: {winners}" for win, winners in _by_award(given)]


def artist_year(wins: list[PastWin], artist: str, year: int) -> list[str]:
    """What an artist won in one year. Empty if nothing."""
    return [_won_for(win, artist) for win in sorted(wins, key=_award_order)
            if win.year == year and artist in _counts_for(win)]


def artist_history(wins: list[PastWin], artist: str) -> list[str]:
    """Everything an artist has won, with the totals first. Empty if nothing."""
    won = sorted((win for win in wins if artist in _counts_for(win)), key=_award_order)
    if not won:
        return []
    families = Counter(win.family for win in won)
    lines = [f"🏆 **{_count(len(won), 'win')}**: "
             + ", ".join(f"{count} {family}" for family, count in families.items())]
    by_year = Counter(win.year for win in won)
    most = max(by_year.values())
    if len(by_year) > 1 and most > 1:
        best = [str(year) for year in sorted(by_year) if by_year[year] == most]
        lines.append(f"📈 Best year: {', '.join(best)} ({_count(most, 'win')}{' each' if len(best) > 1 else ''})")
    for year in years_of(won):
        lines += ["", f"__**{year}**__", *artist_year(won, artist, year)]
    return lines


def _won_for(win: PastWin, artist: str) -> str:
    """The award and what won it: the title when it's the artist's own, or the whole nominee for a member or guest."""
    act, _, title = win.winner.partition(" - ")
    work = title if artist_key(act) == artist_key(artist) else win.winner
    return f"**{win.award}**" + (f": {escape_markdown(work)}" if work else "")
