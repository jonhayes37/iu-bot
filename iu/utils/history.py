"""Shared by the look-back commands (past HMAs and Top 100s): finding an artist, and lines about their years."""

from collections import Counter
from collections.abc import Iterable, Mapping

from utils.songs import artist_key


def matching_names(counts: Mapping[str, int], typed: str) -> list[str]:
    """The artists whose name contains what was typed (or is another name for it), highest count first."""
    typed, key = typed.strip().casefold(), artist_key(typed.strip())
    return [name for name, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0].casefold()))
            if typed in name.casefold() or key == artist_key(name)]


def find_name(names: Iterable[str], value: str) -> str | None:
    """
    The artist as the results spell them, or None. An exact match comes first (two artists can differ only in
    capitals), then the first of `names` that is another spelling or nickname.
    """
    names, value = list(names), value.strip()
    if value in names:
        return value
    return next((name for name in names if artist_key(name) == artist_key(value)), None)


def count_of(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def best_year(years: Iterable[int], noun: str) -> str | None:
    """The year with the most of something, given the year of each. None if no year stands out."""
    by_year = Counter(years)
    most = max(by_year.values())
    if len(by_year) == 1 or most == 1:
        return None
    best = [str(year) for year in sorted(by_year) if by_year[year] == most]
    return f"📈 Best year: {', '.join(best)} ({count_of(most, noun)}{' each' if len(best) > 1 else ''})"
