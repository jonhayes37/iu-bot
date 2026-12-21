"""Database operations for End of Year Top 25 submissions, and the final Top 100s made from them.

Every function about one year takes the awards year it works on (the year of the hub or command that asked).
"""

import sqlite3
from dataclasses import dataclass

from config import Database
from db.connection import db_connection
from utils.nominees import NomineeArtists
from utils.songs import artist_key, split_song, title_key


@dataclass(frozen=True)
class ChartSong:
    """A song in a year's final Top 100."""
    year: int
    place: int
    artist: str                 # as the admin wrote it, with any group in brackets
    title: str
    points: int | None
    artists: NomineeArtists     # who it counts for


def save_top_songs(
    award_year: int, user_id: int, username: str,
    t25_raw: str, t25_clean: str, t25_urls: str,
    hms_raw: str, hms_clean: str, hms_urls: str
):
    """Saves or updates a user's Top 25 and Honorable Mentions, and the same songs as one row each."""
    with db_connection(Database.TOP_SONGS) as conn:
        conn.execute("BEGIN IMMEDIATE")
        # An upsert, not INSERT OR REPLACE: that would delete the row first, and its songs with it
        conn.execute("""
            INSERT INTO eoy_top_songs
            (user_id, award_year, username, top_25_raw, top_25_clean, top_25_urls, hms_raw, hms_clean, hms_urls)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (user_id, award_year) DO UPDATE SET
                username = excluded.username, top_25_raw = excluded.top_25_raw,
                top_25_clean = excluded.top_25_clean, top_25_urls = excluded.top_25_urls,
                hms_raw = excluded.hms_raw, hms_clean = excluded.hms_clean, hms_urls = excluded.hms_urls,
                submitted_at = CURRENT_TIMESTAMP
        """, (user_id, award_year, username, t25_raw, t25_clean, t25_urls, hms_raw, hms_clean, hms_urls))
        _save_songs(conn, award_year, user_id, {"top_25": t25_clean, "honourable_mention": hms_clean})

def _save_songs(conn: sqlite3.Connection, award_year: int, user_id: int, sections: dict[str, str]):
    """Replaces a member's songs for the year with those in the cleaned lists, spelled as in earlier lists."""
    conn.execute("DELETE FROM eoy_list_songs WHERE award_year = ? AND user_id = ?", (award_year, user_id))
    artists, titles = _known_spellings(conn)
    for section, text in sections.items():
        for position, line in enumerate(text.splitlines(), start=1):
            artist, title = split_song(line)
            if artist is not None:
                song = (artist_key(artist), title_key(title))
                artist, title = artists.get(song[0], artist), titles.get(song, title)
            conn.execute("""
                INSERT INTO eoy_list_songs (award_year, user_id, section, position, artist, title)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (award_year, user_id, section, position, artist, title))

def get_artist_spellings() -> dict[str, str]:
    """The most used spelling of every artist in the lists so far, by artist key (utils/songs.py)."""
    with db_connection(Database.TOP_SONGS) as conn:
        return _known_spellings(conn)[0]

def _known_spellings(conn: sqlite3.Connection) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """The most used spelling of each artist, and of each song, in every list so far."""
    artists, titles = {}, {}
    # Least used first, so the most used spelling is the one left in each dictionary
    for (artist,) in conn.execute("""
        SELECT artist FROM eoy_list_songs WHERE artist IS NOT NULL
        GROUP BY artist ORDER BY COUNT(*), artist
    """):
        artists[artist_key(artist)] = artist
    for artist, title in conn.execute("""
        SELECT artist, title FROM eoy_list_songs WHERE artist IS NOT NULL
        GROUP BY artist, title ORDER BY COUNT(*), artist, title
    """):
        titles[(artist_key(artist), title_key(title))] = title
    return artists, titles

def get_user_top_songs(award_year: int, user_id: int) -> dict | None:
    """Fetches a user's existing Top 25 raw submission for the year to pre-populate the modal."""
    with db_connection(Database.TOP_SONGS, row_factory=True) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT top_25_raw, hms_raw
            FROM eoy_top_songs
            WHERE user_id = ? AND award_year = ?
        """, (user_id, award_year))
        row = cursor.fetchone()
        return dict(row) if row else None

def get_all_top_songs(award_year: int) -> list[dict]:
    """Fetches all submissions for the award year to be exported."""
    with db_connection(Database.TOP_SONGS, row_factory=True) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM eoy_top_songs WHERE award_year = ?", (award_year,))
        return [dict(row) for row in cursor.fetchall()]

def save_top_100(award_year: int, songs: list[ChartSong]) -> bool:
    """Saves a year's final ranking, instead of any saved before. Returns whether there was one."""
    with db_connection(Database.TOP_SONGS) as conn:
        conn.execute("BEGIN IMMEDIATE")
        replaced = conn.execute("DELETE FROM eoy_top_100 WHERE award_year = ?", (award_year,)).rowcount > 0
        conn.executemany("INSERT INTO eoy_top_100 (award_year, place, artist, title, points) VALUES (?, ?, ?, ?, ?)",
                         [(award_year, song.place, song.artist, song.title, song.points) for song in songs])
        conn.executemany("""
            INSERT INTO eoy_top_100_artists (award_year, place, artist, relation) VALUES (?, ?, ?, ?)
            ON CONFLICT DO NOTHING
        """, [(award_year, song.place, artist, relation) for song in songs
              for relation, artists in (("credited", song.artists.credited), ("related", song.artists.related))
              for artist in artists])
    return replaced

def get_top_100_songs() -> list[ChartSong]:
    """Every song of every saved Top 100, newest year first and in order."""
    with db_connection(Database.TOP_SONGS) as conn:
        songs = conn.execute("SELECT award_year, place, artist, title, points FROM eoy_top_100 "
                             "ORDER BY award_year DESC, place").fetchall()
        counts_for = conn.execute("SELECT award_year, place, relation, artist FROM eoy_top_100_artists "
                                "ORDER BY rowid").fetchall()
    artists: dict[tuple[int, int, str], list[str]] = {}
    for *song, artist in counts_for:
        artists.setdefault(tuple(song), []).append(artist)
    return [ChartSong(*song, NomineeArtists(*(tuple(artists.get((song[0], song[1], relation), ()))
                                              for relation in ("credited", "related")))) for song in songs]
