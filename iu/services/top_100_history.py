"""
The final Top 100 of each year, as the text of the public look-back commands (commands/top_100.py).

A year appears once an admin has uploaded its ranking with /top-100-set. A song counts for the artists it names
and for the groups in its brackets.
"""

from collections import Counter
from collections.abc import Iterable

from discord.utils import escape_markdown

from db.top_songs import ChartSong
from utils.history import best_year, count_of, find_name, matching_names
from utils.songs import artist_key

# How many artists the leaderboard shows
LEADERBOARD_SIZE = 25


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
    return [f"`{song.place}.` {_name(song)}{_points(song)}" for song in songs
            if song.year == year and first <= song.place <= last]


def number_ones(songs: list[ChartSong]) -> list[str]:
    """Each year's #1, newest first."""
    return [f"**{song.year}**: {_name(song)}{_points(song)}" for song in songs if song.place == 1]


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
        lines += [f"`#{song.place}` {_name_for(song, artist)}{_points(song)}" for song in charted if song.year == year]
    return lines


def leaderboard(songs: list[ChartSong]) -> list[str]:
    """The artists with the most songs. Artists level on songs share a place, the highest charting first."""
    totals = _songs_per_artist(songs)
    highest = {artist: min(song.place for song in songs if artist in _counts_for(song)) for artist in totals}
    ordered = sorted(totals, key=lambda artist: (-totals[artist], highest[artist], artist.casefold()))
    lines = []
    for artist in ordered[:LEADERBOARD_SIZE]:
        place = 1 + sum(total > totals[artist] for total in totals.values())
        lines.append(f"`{place}.` **{escape_markdown(artist)}**: {count_of(totals[artist], 'song')}, "
                     f"highest #{highest[artist]}")
    fewest = totals[ordered[len(lines) - 1]]
    left_out = sum(totals[artist] == fewest for artist in ordered[LEADERBOARD_SIZE:])
    if left_out:
        lines += ["", f"*{left_out} more with {count_of(fewest, 'song')}.*"]
    return lines


def _name(song: ChartSong) -> str:
    return escape_markdown(f"{song.artist} - {song.title}")


def _name_for(song: ChartSong, artist: str) -> str:
    """The title when it's the artist's own song, or the whole name for a member's or a collaboration."""
    return escape_markdown(song.title) if artist_key(song.artist) == artist_key(artist) else _name(song)


def _points(song: ChartSong) -> str:
    return "" if song.points is None else f" · {song.points}"
