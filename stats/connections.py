"""
Taste connections: how everyone's lists overlap, and who connects to whom.

    uv run python -m stats.connections top_100 stats/data/top_100/top_25_2025.txt

Takes the same formats and files as stats.ranked_lists (built for the end of year Top 25 lists, but
any ranked list file works). Saves four charts and a report in stats/output/:

- <file>_taste_network.png: members joined by how many songs they share, in taste groups;
- <file>_shared_songs_map.png: members around a ring and the songs several of them picked between them;
- <file>_overlap_matrix.png: the number of shared songs for every pair;
- <file>_consensus_target.png: how close each member's ranked picks came to the community's Top 15/25.

The network, map and matrix are drawn a second time matching by artist instead of song (two members
connect when they picked any song by the same artist), as <file>_artist_network.png,
<file>_shared_artists_map.png and <file>_artist_overlap_matrix.png.

The community Top N is ranked as in stats.ranked_lists, ties included: `--seed N` repeats a draw there.
"""

import argparse
import random
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from stats.common.network import Connections, bridging_songs, connect, group_favourites
from stats.common.network_charts import (GROUP_NAMES, MIN_EDGE, MIN_PICKERS_ON_MAP, consensus_target,
                                         overlap_matrix, shared_songs_map, taste_network)
from stats.common.parsing import ListFileError, load_lists
from stats.common.report import OUTPUT_DIR, Report, write_report
from stats.common.sections import data_notes
from stats.common.similarity import shared_by_position
from stats.common.tally import Tallies, competition_ranks, rank_by_points, song_of, standing
from stats.ranked_lists import FORMATS, year_of

STRONGEST_PAIRS = 10
FAVOURITES_PER_GROUP = 5


@dataclass(frozen=True)
class Alignment:
    """How close one member's ranked picks came to the community's Top N."""
    member: str
    shared: int  # of their ranked picks, how many made the community Top N
    by_position: float  # the same, weighted by how near they ranked each to where the community did (%)


def build_report(fmt_name: str, path: Path, out_dir: Path, seed: int = 1) -> Report:
    fmt = FORMATS[fmt_name]
    submissions = load_lists(path, expected_count=fmt.ranked + fmt.honourable)
    tallies = Tallies(submissions, ranked=fmt.ranked)
    songs = {s.user: [song_of(p) for p in s.picks] for s in submissions}
    connections = connect(songs)
    # The same, but any song by the same artist counts (a pick with no "//" has no artist to match)
    artists = connect({user: [artist for artist, _ in picks if artist is not None] for user, picks in songs.items()})
    placings = rank_by_points(tallies.songs.values(), random.Random(seed))
    community = [placing.tally.key for placing in placings[:fmt.ranked]]
    alignments = [Alignment(s.user, len({song_of(p) for p in s.picks[:fmt.ranked]} & set(community)),
                            shared_by_position([song_of(p) for p in s.picks[:fmt.ranked]], community))
                  for s in submissions]
    cutoff_drawn = len(placings) > fmt.ranked and standing(placings[fmt.ranked - 1].tally) == \
        standing(placings[fmt.ranked].tally)
    video = fmt.title.format(year=year_of(path))
    members = connections.members
    pairs = len(members) * (len(members) - 1) // 2
    total_shared = sum(len(songs) for songs in connections.shared.values())

    report = Report(f"Taste connections: {video}", f"Source: {path.name}",
                    f"{len(members)} members, {pairs} pairs: {len(connections.shared)} pairs share at least one "
                    f"song, {pairs - len(connections.shared)} share none",
                    f"On average a pair shares {total_shared / pairs if pairs else 0:.1f} songs",
                    f"Matching by artist instead: {len(artists.shared)} pairs share at least one artist, "
                    f"{len(artists.shared.keys() - connections.shared.keys())} of them no song")
    _groups(report, connections, tallies.song_name)
    _bridges(report, connections, tallies)
    _strongest(report, connections, tallies.song_name)
    _members(report, connections)
    _alignment(report, connections, alignments, fmt.ranked)
    _artist_connections(report, artists, connections, tallies)
    _charts(report, connections, artists, tallies, video, out_dir / path.stem, alignments, fmt.ranked)
    data_notes(report, tallies, *([f"The last places of the community Top {fmt.ranked} were tied and decided by the "
                                   f"random draw (seed {seed}; add --seed {seed} to repeat it)."]
                                  if cutoff_drawn else []))
    return report


def _group_label(connections: Connections, member: str) -> str:
    group = connections.group_of(member)
    return "-" if group is None else f"{group + 1} ({GROUP_NAMES[group]})"


def _groups(report: Report, connections: Connections, name: Callable[[object], str], noun: str = "song"):
    title = "Taste groups" if noun == "song" else f"Taste groups by {noun}"
    report.section(title, f"Members who share more {noun}s with each other than with everyone else, found by "
                          f"community detection. Each group's shared favourites are the {noun}s most of its "
                          "members picked.")
    for number, group in enumerate(connections.groups, start=1):
        report.line()
        report.line(f"Group {number} ({GROUP_NAMES[number - 1]}): {', '.join(group)}")
        for key, count in group_favourites(connections, group)[:FAVOURITES_PER_GROUP]:
            report.line(f"  {count} of {len(group)}: {name(key)}")
    if connections.ungrouped:
        report.line()
        report.line(f"In no group: {', '.join(connections.ungrouped)}")
    if not connections.groups:
        report.line(f"No groups: nobody shares {'a' if noun == 'song' else 'an'} {noun}.")


def _bridges(report: Report, connections: Connections, tallies: Tallies):
    rows = [[tallies.song_name(song), f"{groups} of {len(connections.groups)}", picks]
            for song, groups, picks in bridging_songs(connections)[:15]]
    report.section("Songs that bridge the groups", "Picked in more than one taste group.")
    report.table(["Song", "Groups", "Picks"], rows)


def _pair_rows(connections: Connections, shared: dict, name: Callable[[object], str]) -> list[list]:
    """Pair, how many they share and what, most shared first (by name when level)."""
    pairs = sorted(shared.items(), key=lambda item: (-len(item[1]), sorted(item[0])))
    return [[" ↔ ".join(sorted(pair, key=connections.members.index)), len(keys), ", ".join(name(k) for k in keys)]
            for pair, keys in pairs[:STRONGEST_PAIRS]]


def _strongest(report: Report, connections: Connections, name: Callable[[object], str], noun: str = "song"):
    title = "Strongest connections" if noun == "song" else f"Strongest {noun} connections"
    report.section(title, f"The pairs with the most {noun}s in common.")
    report.table(["Pair", "Shared", f"{noun.capitalize()}s"], _pair_rows(connections, connections.shared, name))


def _artist_connections(report: Report, artists: Connections, songs: Connections, tallies: Tallies):
    """The taste groups and pairs again, counting two members as connected when they picked the same artist."""
    _groups(report, artists, tallies.artist_name, noun="artist")
    _strongest(report, artists, tallies.artist_name, noun="artist")
    only = {pair: keys for pair, keys in artists.shared.items() if pair not in songs.shared}
    report.section("Connected by artist, not by song",
                   f"Pairs who picked none of the same songs but some of the same artists ({len(only)} pairs), "
                   "most artists in common first.")
    report.table(["Pair", "Shared", "Artists"], _pair_rows(artists, only, tallies.artist_name))


def _members(report: Report, connections: Connections):
    rows = []
    for member in connections.members:
        partners = connections.partners(member)
        closest = ", ".join(f"{other} ({n})" for other, n in partners if n == partners[0][1]) if partners else "-"
        rows.append([member, _group_label(connections, member), len(partners), sum(n for _, n in partners), closest])
    rows.sort(key=lambda row: (-row[2], -row[3], row[0].casefold()))
    report.section("Each member's connections",
                   f"Connected: how many of the other {len(connections.members) - 1} members they share at least "
                   "one song with. Shared: their shared songs added up over every pair.")
    report.table(["Member", "Group", "Connected", "Shared", "Closest"], rows)


def _alignment(report: Report, connections: Connections, alignments: list[Alignment], top_n: int):
    ordered = sorted(alignments, key=lambda a: (-a.shared, -a.by_position, a.member.casefold()))
    report.section(f"Closest to the community Top {top_n}",
                   f"Shared: how many of each member's {top_n} ranked picks made the community Top {top_n}. By "
                   "position: the same, counting each song less the further their placing was from the community's.")
    report.table(["#", "Member", "Group", "Shared", "By position"],
                 [[rank, a.member, _group_label(connections, a.member), a.shared, f"{a.by_position:.0f}%"]
                  for rank, a in competition_ranks(ordered, lambda a: a.shared)])


def _charts(report: Report, connections: Connections, artists: Connections, tallies: Tallies, video: str,
            stem: Path, alignments: list[Alignment], top_n: int):
    report.section("Charts")
    results = [
        taste_network(connections, title=f"Nearest Neighbours - {video}",
                      path=stem.with_name(f"{stem.name}_taste_network.png")),
        shared_songs_map(connections, tallies.song_name, title=f"Song Connections - {video}",
                         path=stem.with_name(f"{stem.name}_shared_songs_map.png")),
        consensus_target(connections, {a.member: a.shared for a in alignments}, top_n,
                         title=f"Closest to the Community - {video}",
                         path=stem.with_name(f"{stem.name}_consensus_target.png")),
        taste_network(artists, title=f"Nearest Neighbours by Artist - {video}",
                      path=stem.with_name(f"{stem.name}_artist_network.png"), noun="artist"),
        shared_songs_map(artists, tallies.artist_name, title=f"Artist Connections - {video}",
                         path=stem.with_name(f"{stem.name}_shared_artists_map.png"), noun="artist"),
    ]
    matrices = [overlap_matrix(connections, title=f"Overlap Matrix - {video}",
                               path=stem.with_name(f"{stem.name}_overlap_matrix.png")),
                overlap_matrix(artists, title=f"Artist Overlap Matrix - {video}",
                               path=stem.with_name(f"{stem.name}_artist_overlap_matrix.png"), noun="artist")]
    for result in results:
        report.line(f"Saved {result.path}")
        for label in result.crowded:
            report.line(f"  Couldn't find a clear spot for the label {label!r}; it overlaps something.")
    for matrix in matrices:
        report.line(f"Saved {matrix}")
    report.line(f"(The networks draw pairs sharing {MIN_EDGE}+ songs or artists; the maps show songs or artists on "
                f"{MIN_PICKERS_ON_MAP}+ lists. The artist charts have their own taste groups, so their colours "
                "don't match the song charts'.)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("format", choices=FORMATS)
    parser.add_argument("path", type=Path, help="the file IU exported")
    parser.add_argument("--seed", type=int, help="repeat an earlier random draw for ties at the Top N cutoff")
    parser.add_argument("--out-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args(argv)
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1, 1_000_000)
    try:
        report = build_report(args.format, args.path, args.out_dir, seed)
    except (ListFileError, FileNotFoundError) as ex:
        print(f"Error: {ex}", file=sys.stderr)
        return 1
    write_report(report, f"{args.path.stem}_connections_report", args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
