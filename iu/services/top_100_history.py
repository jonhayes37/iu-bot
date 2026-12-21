"""
The final Top 100 of each year, as the text of the public look-back commands (commands/top_100.py).

A year appears once an admin has uploaded its ranking with /top-100-set. A song counts for the artists it names
and for the groups in its brackets.
"""

from collections import Counter
from collections.abc import Callable, Iterable

from discord.utils import escape_markdown

from db.top_songs import ChartSong
from utils.history import best_year, count_of, find_name, matching_names
from utils.songs import artist_key

# How many artists the leaderboards show
LEADERBOARD_SIZE = 25
# What a #1 scores in the points leaderboard, whatever points it had; each place below scores one less
CHART_POINTS_AT_1 = 100


def years_of(songs: Iterable[ChartSong]) -> list[int]:
    """The years with a ranking, newest first."""
    return sorted({song.year for song in songs}, reverse=True)


def _songs_per_artist(songs: Iterable[ChartSong]) -> Counter[str]:
    return Counter(artist for song in songs for artist in _counts_for(song))


def _counts_for(song: ChartSong) -> set[str]:
    return {*song.artists.credited, *song.artists.related}


def matching_artists(songs: list[ChartSong], typed: str) -> list[str]:
    """The artists with a charting song whose name contains what was typed, most songs first."""
    return matching_names(_songs_per_artist(songs), typed)


def find_artist(songs: list[ChartSong], value: str) -> str | None:
    """The artist as the rankings spell them, or None if they never charted."""
    return find_name(matching_artists(songs, ""), value)


def year_chart(songs: list[ChartSong], year: int, first: int, last: int) -> list[str]:
    """One year's songs from place `first` to place `last`, with their points."""
    return [f"**{song.place}.** {_points(song)}{_name(song)}" for song in songs
            if song.year == year and first <= song.place <= last]


def number_ones(songs: list[ChartSong]) -> list[str]:
    """Each year's #1, newest first."""
    return [f"**{song.year}**: {_points(song)}{_name(song)}" for song in songs if song.place == 1]


def artist_history(songs: list[ChartSong], artist: str) -> list[str]:
    """An artist's charting songs by year, newest first, after their totals."""
    charted = [song for song in songs if artist in _counts_for(song)]
    highest = min(song.place for song in charted)
    peaks = [f"{_name_for(song, artist)} ({song.year})" for song in charted if song.place == highest]
    lines = [f"🎵 **{count_of(len(charted), 'song')}** in the Top 100", f"🏆 Highest: #{highest}, {' / '.join(peaks)}"]
    best = best_year((song.year for song in charted), "song")
    lines += [best] if best else []
    for year in years_of(charted):
        lines += ["", f"__**{year}**__"]
        lines += [f"**{song.place}.** {_points(song)}{_name_for(song, artist)}" for song in charted
                  if song.year == year]
    return lines


def leaderboard(songs: list[ChartSong]) -> list[str]:
    """The artists with the most songs. Artists level on songs share a place, the highest charting first."""
    totals = _songs_per_artist(songs)
    highest = _highest_places(songs, totals)
    return _top(totals, lambda artist: (highest[artist],),
                lambda artist: (count_of(totals[artist], "song"), f"highest #{highest[artist]}"),
                lambda total: count_of(total, "song"))


def point_leaders(songs: list[ChartSong]) -> list[str]:
    """
    The artists with the most chart points: a song scores 101 minus its place (100 at #1, 1 at #100) in its year,
    and an artist's points are those of every song that counts for them. Level artists share a place, the one
    with more songs first, then the highest charting.
    """
    points = Counter({artist: 0 for artist in _songs_per_artist(songs)})
    for song in songs:
        for artist in _counts_for(song):
            points[artist] += CHART_POINTS_AT_1 + 1 - song.place
    totals, highest = _songs_per_artist(songs), _highest_places(songs, points)
    return _top(points, lambda artist: (-totals[artist], highest[artist]),
                lambda artist: (_pts(points[artist]), count_of(totals[artist], "song")), _pts)


def _highest_places(songs: list[ChartSong], artists: Iterable[str]) -> dict[str, int]:
    return {artist: min(song.place for song in songs if artist in _counts_for(song)) for artist in artists}


def _top(totals: Counter[str], then: Callable[[str], tuple], describe: Callable[[str], tuple[str, str]],
         amount: Callable[[int], str]) -> list[str]:
    """
    The LEADERBOARD_SIZE artists with the highest totals, ordered by `then` when level, and how many more are
    level with the last one. Artists level on their total share a place. `describe` gives what goes in the
    square brackets before an artist and in the round ones after.
    """
    ordered = sorted(totals, key=lambda artist: (-totals[artist], *then(artist), artist.casefold()))
    lines = []
    for artist in ordered[:LEADERBOARD_SIZE]:
        place = 1 + sum(total > totals[artist] for total in totals.values())
        total, details = describe(artist)
        lines.append(f"**{place}.** [{total}] {escape_markdown(artist)} ({details})")
    fewest = totals[ordered[len(lines) - 1]]
    left_out = sum(totals[artist] == fewest for artist in ordered[LEADERBOARD_SIZE:])
    if left_out:
        lines += ["", f"*{left_out} more with {amount(fewest)}.*"]
    return lines


def _name(song: ChartSong) -> str:
    return escape_markdown(f"{song.artist} - {song.title}")


def _name_for(song: ChartSong, artist: str) -> str:
    """The title when it's the artist's own song, or the whole name for a member's or a collaboration."""
    return escape_markdown(song.title) if artist_key(song.artist) == artist_key(artist) else _name(song)


def _points(song: ChartSong) -> str:
    """The song's points in square brackets, followed by a space, or nothing if they aren't known."""
    return "" if song.points is None else f"[{_pts(song.points)}] "


def _pts(points: int) -> str:
    return f"{points} {'pt' if points == 1 else 'pts'}"
