"""
The clip list for the honourable mentions video that goes with the end of year Top 100.

    uv run python -m stats.honourable_mentions stats/data/top_100/top_25_2026.txt \\
        stats/data/top_100/honourable_mentions_2026.txt --seed 518862

Everyone gets 4 slots: their 3 honourable mentions, except any that made the Top 100, topped up with the
highest picks on their own Top 25 that didn't make it. A song that lands in more than one member's slots is
one clip crediting all of them. Each clip is one line, A to Z by artist:

    Artist - Song: Member (HM), Member (#14)

(HM) marks an honourable mention and (#14) the song's place on that member's Top 25. The Top 100 is the
ranking `ranked_lists top_100` makes; when its random draw decides the cutoff, pass that report's --seed.
"""

import argparse
import random
import sys
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

from stats.common.parsing import ListFileError, Pick, load_lists
from stats.common.report import OUTPUT_DIR, Report, write_report
from stats.common.tally import Placing, SongKey, Tallies, rank_by_points, song_of, standing
from stats.ranked_lists import year_of

HM = "HM"


class SeedNeededError(ValueError):
    """The random draw decides who makes the cutoff, so the ranking needs the Top 100 report's seed."""


@dataclass(frozen=True)
class VideoFormat:
    """How many picks each file has, how many songs make the main video, and the slots per member."""
    ranked: int = 25  # picks per Top list
    honourable: int = 3  # honourable mentions per member
    cutoff: int = 100  # songs in the main video
    slots: int = 4  # clips per member in the honourable mentions video


TOP_100 = VideoFormat()


@dataclass(frozen=True)
class Credit:
    """One member's claim to a clip."""
    member: str
    source: str  # HM, or the song's place on the member's Top list ("#14")

    def __str__(self) -> str:
        return f"{self.member} ({self.source})"


def top_places(tallies: Tallies, cutoff: int, seed: int | None) -> dict[SongKey, Placing]:
    """The songs that made the cutoff, with their placings. Raises SeedNeededError when only a seed can decide."""
    placings = rank_by_points(tallies.songs.values(), random.Random(seed or 0))
    if seed is None and len(placings) > cutoff and standing(placings[cutoff - 1].tally) == standing(
            placings[cutoff].tally):
        raise SeedNeededError(f"The random draw decides the Top {cutoff} cutoff: pass the --seed the Top {cutoff} "
                              "report used, so both agree on who made it.")
    return {placing.tally.key: placing for placing in placings[:cutoff]}


def member_slots(honourable: Sequence[Pick], ranked: Sequence[Pick], top: Collection[SongKey],
                 slots: int) -> dict[SongKey, str]:
    """
    One member's clips, each with where it came from: the honourable mentions that missed the cutoff, then
    their highest Top list picks that missed it until the slots are full. A song is only used once.
    """
    chosen: dict[SongKey, str] = {}
    for pick in honourable:
        if song_of(pick) not in top:
            chosen.setdefault(song_of(pick), HM)
    for pick in ranked:
        if len(chosen) >= slots:
            break
        if song_of(pick) not in top:
            chosen.setdefault(song_of(pick), f"#{pick.rank}")
    return chosen


class HonourableMentionsReport:
    """Works out every member's slots and lays out the clip list."""

    def __init__(self, top_path: Path, hm_path: Path, seed: int | None, fmt: VideoFormat = TOP_100):
        self.fmt, self.seed = fmt, seed
        ranked = load_lists(top_path, expected_count=fmt.ranked)
        honourable = load_lists(hm_path, expected_count=fmt.honourable)
        self.top = top_places(Tallies(ranked, ranked=fmt.ranked), fmt.cutoff, seed)
        self.names = Tallies([*ranked, *honourable])  # the most common spelling across both files
        self.ranked = {s.user: s.picks for s in ranked}
        self.honourable = {s.user: s.picks for s in honourable}
        self.members = list(self.ranked) + [user for user in self.honourable if user not in self.ranked]
        self.slots = {user: member_slots(self.honourable.get(user, ()), self.ranked.get(user, ()), self.top,
                                         fmt.slots) for user in self.members}
        self.report = Report(f"Honourable Mentions {year_of(hm_path)}".rstrip(), *self._summary())

    def clips(self) -> dict[SongKey, list[Credit]]:
        """Every clip and who it credits, members in file order."""
        clips: dict[SongKey, list[Credit]] = {}
        for user in self.members:
            for key, source in self.slots[user].items():
                clips.setdefault(key, []).append(Credit(user, source))
        return clips

    def song(self, key: SongKey) -> str:
        artist, _ = key
        title = self.names.title(key)
        return f"{self.names.artist_name(artist)} - {title}" if artist else title

    def _summary(self) -> list[str]:
        clips = self.clips()
        shared = sum(len(credits) > 1 for credits in clips.values())
        return [f"{len(self.members)} members, {sum(map(len, self.slots.values()))} slots, {len(clips)} clips "
                f"({shared} shared by more than one member)",
                f"(HM) is an honourable mention; (#N) is the song's place on that member's Top {self.fmt.ranked}."]

    def build(self) -> Report:
        clips = self.clips()
        self.report.section("Clips", "A to Z by artist.")
        for key in sorted(clips, key=lambda k: self.song(k).casefold()):
            self.report.line(f"{self.song(key)}: {', '.join(map(str, clips[key]))}")
        self._by_member()
        self._made_the_top()
        self._data_notes()
        return self.report

    def _by_member(self):
        self.report.section("By member")
        for user in self.members:
            self.report.line(f"{user}: " + ", ".join(f"{self.song(key)} ({source})"
                                                    for key, source in self.slots[user].items()))

    def _made_the_top(self):
        placings = [(user, self.top[song_of(pick)])
                    for user in self.members for pick in self.honourable.get(user, ()) if song_of(pick) in self.top]
        rows = [(user, self.song(p.tally.key), f"{p.place}{'*' if p.drawn else ''}") for user, p in placings]
        notes = [f"Replaced by the member's next Top {self.fmt.ranked} pick outside it."]
        if self.seed is None and any(p.drawn for _, p in placings):
            notes.append("* The random draw placed it; pass the Top 100 report's --seed for the same place.")
        elif any(p.drawn for _, p in placings):
            notes.append("* The random draw placed it, as in the Top 100 report.")
        self.report.section(f"Honourable mentions that made the Top {self.fmt.cutoff}", *notes)
        self.report.table(["Member", "Song", "Place"], rows)

    def _data_notes(self):
        notes = []
        for user in self.members:
            ranked = {song_of(pick) for pick in self.ranked.get(user, ())}
            for pick in self.honourable.get(user, ()):
                if song_of(pick) in ranked:
                    notes.append(f"{user}: honourable mention {pick.text} is also on their Top {self.fmt.ranked}; "
                                 "it's used once, as the honourable mention")
            if user not in self.honourable:
                notes.append(f"{user}: no honourable mentions, so every slot comes from their Top {self.fmt.ranked}")
            if user not in self.ranked:
                notes.append(f"{user}: honourable mentions but no Top {self.fmt.ranked} list")
            if len(self.slots[user]) < self.fmt.slots:
                notes.append(f"{user}: only {len(self.slots[user])} of {self.fmt.slots} slots filled "
                             f"(not enough picks outside the Top {self.fmt.cutoff})")
        notes += [f"Counted as one: {' / '.join(spellings)}" for spellings in self.names.merged_spellings()]
        self.report.section("Data notes", *[f"- {note}" for note in notes or ["(none)"]])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("top_path", type=Path, help="the Top 25 file IU exported (top_25_<year>.txt)")
    parser.add_argument("hm_path", type=Path, help="the honourable mentions file (honourable_mentions_<year>.txt)")
    parser.add_argument("--seed", type=int, help="the Top 100 report's seed, when its draw decides the cutoff")
    parser.add_argument("--out-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args(argv)
    try:
        report = HonourableMentionsReport(args.top_path, args.hm_path, args.seed).build()
    except (ListFileError, FileNotFoundError, SeedNeededError) as ex:
        print(f"Error: {ex}", file=sys.stderr)
        return 1
    write_report(report, f"{args.hm_path.stem}_clips", args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
