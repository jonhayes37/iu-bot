"""The report sections every list video shares, so they read the same in every report."""

import difflib
import itertools
from collections import defaultdict

from stats.common.report import Report
from stats.common.tally import Tallies, competition_ranks

# Two different artist or title keys at least this alike are listed as a possible typo
SIMILAR = 0.8


def who(names: list[str]) -> str:
    """Names in the order given, each once, with (xN) for anyone listed several times."""
    counts: dict[str, int] = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    return ", ".join(name if n == 1 else f"{name} (x{n})" for name, n in counts.items())


def most_picked_songs(report: Report, tallies: Tallies, scored: bool, note: str = ""):
    """Songs on more than one list. `scored` adds a points column."""
    songs = sorted((t for t in tallies.songs.values() if t.picks > 1),
                   key=lambda t: (-t.picks, -t.points, tallies.song_name(t.key).casefold()))
    report.section("Most picked songs", f"Songs picked more than once{note}.")
    rows = [[rank, tallies.song_name(t.key), t.picks, *([t.points] if scored else []), who(t.pickers)]
            for rank, t in competition_ranks(songs, lambda t: t.picks)]
    report.table(["#", "Song", "Picks", *(["Points"] if scored else []), "Picked by"], rows)


def most_picked_artists(report: Report, tallies: Tallies):
    artists = sorted((t for t in tallies.artists.values() if t.picks > 1),
                     key=lambda t: (-t.picks, -len(set(t.pickers)), tallies.artist_name(t.key).casefold()))
    total = sum(t.picks for t in tallies.songs.values())
    report.section("Most picked artists", "Artists picked more than once.")
    report.table(["#", "Artist", "Picks", "Members", "Songs", "Share"],
                 [[rank, tallies.artist_name(t.key), t.picks, len(set(t.pickers)), len(t.songs),
                   f"{t.picks / total:.1%}"]
                  for rank, t in competition_ranks(artists, lambda t: t.picks)])


def most_songs_per_artist(report: Report, tallies: Tallies):
    artists = sorted((t for t in tallies.artists.values() if len(t.songs) > 1),
                     key=lambda t: (-len(t.songs), tallies.artist_name(t.key).casefold()))
    report.section("Most different songs by one artist")
    report.table(["#", "Artist", "Songs", "Titles"],
                 [[rank, tallies.artist_name(t.key), len(t.songs),
                   ", ".join(sorted((tallies.title(s) for s in t.songs), key=str.casefold))]
                  for rank, t in competition_ranks(artists, lambda t: len(t.songs))])


def _alike(a: str, b: str) -> bool:
    return difflib.SequenceMatcher(None, a, b).ratio() >= SIMILAR


def _artists_alike(a: str, b: str) -> bool:
    """Alike, or one name inside the other ("Jiwon" and "Huh Jiwon"), ignoring names under 4 letters."""
    shorter, longer = sorted((a, b), key=len)
    return _alike(a, b) or (len(shorter) >= 4 and shorter in longer)


def _with_picks(tallies: Tallies, keys) -> str:
    return ", ".join(f"{tallies.song_name(k)} ({tallies.songs[k].picks})" for k in keys)


def mismatch_checks(report: Report, tallies: Tallies):
    """Picks that may be one song or artist typed two ways, for checking by eye before trusting the counts."""
    by_title = defaultdict(list)
    for key in tallies.songs:
        by_title[key[1]].append(key)
    same_title = sorted((keys for keys in by_title.values() if len({artist for artist, _ in keys}) > 1),
                        key=lambda keys: tallies.title(keys[0]).casefold())
    report.section("Check: same title under different artists",
                   "One song credited to different artists (a member's name instead of the group's, a typo), "
                   "or different songs that share a title.")
    for keys in same_title:
        report.line(f"  - {_with_picks(tallies, sorted(keys, key=lambda k: -tallies.songs[k].picks))}")
    if not same_title:
        report.line("(none)")

    names = sorted(tallies.artists, key=lambda k: tallies.artist_name(k).casefold())
    similar = [(a, b) for a, b in itertools.combinations(names, 2) if _artists_alike(a, b)]
    report.section("Check: similar artist names", "Counted as different artists. Add the same artist to "
                                                  "ARTIST_ALIASES in common/normalize.py.")
    for a, b in similar:
        report.line(f"  - {tallies.artist_name(a)} ({tallies.artists[a].picks})  <>  "
                    f"{tallies.artist_name(b)} ({tallies.artists[b].picks})")
    if not similar:
        report.line("(none)")

    report.section("Check: similar titles by one artist", "Counted as different songs.")
    found = False
    for artist in names:
        titles = list(tallies.artists[artist].songs)
        for a, b in itertools.combinations(titles, 2):
            if _alike(a[1], b[1]):
                report.line(f"  - {_with_picks(tallies, (a, b))}")
                found = True
    if not found:
        report.line("(none)")


def raw_listings(report: Report, tallies: Tallies):
    """Every song and artist, including the ones picked once, for skimming for typos."""
    artists = sorted(tallies.artists.values(),
                     key=lambda t: (-len(t.songs), -t.picks, tallies.artist_name(t.key).casefold()))
    report.section("Raw: every artist by unique songs", "Each song with how many times it was picked.")
    report.table(["Artist", "Songs", "Picks", "Titles"],
                 [[tallies.artist_name(t.key), len(t.songs), t.picks,
                   ", ".join(f"{tallies.title(s)} ({tallies.songs[s].picks})"
                             for s in sorted(t.songs, key=lambda s: (-tallies.songs[s].picks,
                                                                     tallies.title(s).casefold())))]
                  for t in artists])

    songs = sorted(tallies.songs.values(), key=lambda t: (-t.picks, tallies.song_name(t.key).casefold()))
    report.section("Raw: every song by picks")
    report.table(["Song", "Picks", "Picked by"], [[tallies.song_name(t.key), t.picks, who(t.pickers)] for t in songs])

    by_picks = sorted(tallies.artists.values(), key=lambda t: (-t.picks, tallies.artist_name(t.key).casefold()))
    report.section("Raw: every artist by total picks")
    report.table(["Artist", "Picks", "Songs", "Members"],
                 [[tallies.artist_name(t.key), t.picks, len(t.songs), len(set(t.pickers))] for t in by_picks])


def data_notes(report: Report, tallies: Tallies, *extra: str):
    """Picks with no artist, spellings counted as one, and anything else the report needs to flag."""
    notes = [f"No '//' between artist and song, so counted as a song with no artist: {user} #{pick.rank} "
             f"{pick.text!r}" for user, pick in tallies.unsplit]
    notes += [f"Counted as one: {' / '.join(spellings)}" for spellings in tallies.merged_spellings()]
    notes += extra
    report.section("Data notes", *(f"- {note}" for note in notes or ["Nothing to note."]))
