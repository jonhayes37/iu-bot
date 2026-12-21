"""Reads the file with a year's final Top 100 (/top-100-set), and works out who each song counts for."""

import re
from collections import Counter
from dataclasses import dataclass

from db.hmas import get_nominee_credits
from db.top_songs import ChartSong, get_top_100_songs
from services.artist_credits import ArtistCredits
from utils.nominees import parse_song_artists
from utils.songs import artist_key, title_key

LONGEST_RANKING = 100

_PLACE = re.compile(r"^#?(?P<place>\d{1,3})\s*[.):]\s*(?P<song>.+)$")
_POINTS = re.compile(r"\s*\|\s*(?P<points>\d+)(?:\s*(?:points?|pts?))?$", re.IGNORECASE)


class RankingFileError(ValueError):
    """The file can't be used. `problems` says why, one line each."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class ReadRanking:
    """A year's ranking in order, and notes about what the admin should check."""
    songs: list[ChartSong]
    notes: list[str]


def read_ranking(year: int, text: str) -> ReadRanking:
    """
    The ranking in a file of lines like "26. Dayoung (WJSN) // What's a girl to do | 40", where the points are
    optional. Raises RankingFileError, naming every bad line, unless the places run 1, 2, 3... with none missing.
    """
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    rows, problems = [], []
    for line in lines[:LONGEST_RANKING + 1]:
        row = _read_line(line)
        if row is None:
            problems.append(f"Not like `1. Artist // Title | points`: {line}")
        elif row[0] != len(rows) + len(problems) + 1:
            problems.append(f"Expected place {len(rows) + len(problems) + 1}: {line}")
        else:
            rows.append(row)
    if not lines:
        problems.append("The file is empty.")
    if len(lines) > LONGEST_RANKING:
        problems.append(f"It has {len(lines)} songs, but a ranking has {LONGEST_RANKING} at most.")
    if problems:
        raise RankingFileError(problems)

    earlier = ArtistCredits(year, [(credit.award_year, credit.artists) for credit in get_nominee_credits()]
                            + [(song.year, song.artists) for song in get_top_100_songs() if song.year != year])
    songs = [ChartSong(year, place, artist, title, points,
                       earlier.spelled_as_before(parse_song_artists(artist, title, earlier.units)))
             for place, artist, title, points in rows]
    notes = _repeated(songs) + earlier.notes_on([song.artists for song in songs], first_time="New artist")
    if len(songs) < LONGEST_RANKING:
        notes.insert(0, f"⚠️ This ranking has {len(songs)} songs, not {LONGEST_RANKING}.")
    return ReadRanking(songs, notes)


def _read_line(line: str) -> tuple[int, str, str, int | None] | None:
    """(place, artist, title, points), or None if the line isn't laid out like that."""
    match = _PLACE.match(line)
    if not match:
        return None
    song, points = match["song"], None
    if found := _POINTS.search(song):
        song, points = song[:found.start()], int(found["points"])
    artist, _, title = (part.strip() for part in song.partition("//"))
    return (int(match["place"]), artist, title, points) if artist and title else None


def _repeated(songs: list[ChartSong]) -> list[str]:
    """A note about songs that look like they are in the ranking twice."""
    keys = [(artist_key(song.artist), title_key(song.title)) for song in songs]
    times = Counter(keys)
    repeated = [f"{song.artist} // {song.title} (#{song.place})" for song, key in zip(songs, keys) if times[key] > 1]
    return [f"⚠️ In the ranking more than once: {', '.join(repeated)}"] if repeated else []
