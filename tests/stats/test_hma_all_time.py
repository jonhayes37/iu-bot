"""The all-time HMA stats."""

import pytest

from stats import hma_all_time
from stats.common.database import load_awards
from stats.hma_all_time import Acts, AllTime, main, ranked


def _section(text: str, title: str) -> list[str]:
    """The lines under a heading that starts with `title`."""
    blocks = [block.splitlines() for block in text.split("\n\n")]
    return next(block[1:] for block in blocks if block[0].startswith(f"**{title}"))


class TestActs:
    """Members count towards their group."""

    @staticmethod
    def _of(snapshot, nominee, others=(), own=False):
        snapshot.award(2021, "best_collab", [nominee, *others], winners=[nominee])
        awards = load_awards(snapshot.folder)
        return Acts(awards, own).of(next(found for found in awards[0].nominees if found.name == nominee))

    def test_a_member_counts_for_the_group_only(self, snapshot):
        assert self._of(snapshot, "Yeji (Itzy) - River") == {"Itzy"}

    def test_or_as_themselves_when_asked(self, snapshot):
        assert self._of(snapshot, "Yeji (Itzy) - River", own=True) == {"Yeji"}

    def test_an_artist_without_a_group_counts_as_themselves(self, snapshot):
        assert self._of(snapshot, "Yena ft. Bibi - Smiley") == {"Yena", "Bibi"}

    def test_a_guest_from_outside_the_group_is_kept(self, snapshot):
        assert self._of(snapshot, "Minnie (i-dle) & Loco - Not Ok", ["Minnie (i-dle)"]) == {"i-dle", "Loco"}

    def test_the_group_belongs_to_whoever_is_never_nominated_without_one(self, snapshot):
        assert self._of(snapshot, "IU ft. Suga (BTS) - Eight", ["IU - Lilac"]) == {"IU", "BTS"}


class TestRanked:
    """The "5 - IVE" lines."""

    def test_highest_first_then_by_name(self):
        assert ranked([(1, "b"), (2, "c"), (1, "A")], 5) == ["2 - c", "1 - A", "1 - b"]

    def test_everyone_level_with_the_last_place_is_included(self):
        assert ranked([(3, "a"), (2, "b"), (2, "c"), (1, "d")], 2) == ["3 - a", "2 - b", "2 - c"]

    def test_a_long_tie_at_the_end_is_only_counted(self):
        assert ranked([(3, "a"), *((1, f"n{i}") for i in range(20))], 5) == ["3 - a", "1 - 20 tied"]

    def test_nothing_to_rank(self):
        assert ranked([], 5) == ["None"]


@pytest.fixture(name="report")
def _report(snapshot):
    """Three years: IVE wins in 2021 and 2022, Itzy (through Yeji) in 2022, and XG never wins."""
    snapshot.award(2020, "soty", ["IVE - A", "XG - B"], winners=["IVE - A"])
    snapshot.award(2021, "soty", ["IVE - A", "XG - B", "Loco - C"], winners=["IVE - A"], ballots=[
        ("IVE - A", "XG - B", "Loco - C"), ("IVE - A", "XG - B", None), ("XG - B", "IVE - A", None)])
    snapshot.award(2022, "soty", ["IVE - A", "XG - B"], winners=["IVE - A"], ballots=[("IVE - A", "XG - B", None)])
    snapshot.award(2022, "best_dance_cover", ["Yeji (Itzy) - River", "XG - B"], winners=["Yeji (Itzy) - River"],
                   ballots=[("Yeji (Itzy) - River", "XG - B", None), ("XG - B", "Yeji (Itzy) - River", None)])
    snapshot.award(2022, "meme_cb", ["JYP", "XG"], winners=["JYP"], ballots=[("XG", "JYP", None)])
    return AllTime(load_awards(snapshot.folder)).text()


@pytest.mark.parametrize("title, lines", [
    ("Most Daesang Nominations", ["3 - IVE", "3 - XG", "1 - Loco"]),
    ("Most Bonsang Nominations", ["1 - Itzy", "1 - XG"]),
    ("Most Daesang Wins", ["3 - IVE"]),
    ("Highest Daesang Win %, minimum 3 nominations (Avg. 42.9%)", ["100.0% - IVE (3 of 3)"]),
    ("Highest Bonsang Win %, minimum 4 nominations (Avg. 50.0%)", ["None"]),
    ("Highest Share of Ballots, Daesang Winners", ["100.0% - IVE - A, 2021 Song of the Year (3 of 3)",
                                                   "100.0% - IVE - A, 2022 Song of the Year (1 of 1)"]),
    ("Most Overall Wins (Daesang + Bonsang + Fun)", ["3 - IVE (3 + 0 + 0)", "1 - Itzy (0 + 1 + 0)",
                                                     "1 - JYP (0 + 0 + 1)"]),
    ("Most Nominations Without a Win", ["5 - XG", "1 - Loco"]),
    ("Most Different Awards Won", ["1 - Itzy", "1 - IVE", "1 - JYP"]),
    ("Most Nominations in One Year", ["3 - XG (2022)"]),
    ("Most Consecutive Years With a Win", ["3 - IVE (2020-2022)"]),
    ("Most Consecutive Years With a Nomination", ["3 - IVE (2020-2022)", "3 - XG (2020-2022)"]),
    ("Most 2nd Place Finishes", ["4 - XG"]),
    ("Closest Wins, tied on points", ["2022 Best Dance Cover: Yeji (Itzy) - River over XG - B (5 points each)",
                                      "2 more awards were won by a single point"]),
    ("Largest Winning Margins", ["1 point - IVE - A, 2021 Song of the Year (8 to 7)"]),
    ("Highest Share of Ballots Without Winning", ["100.0% - XG - B, 2021 Song of the Year (3 of 3)"]),
])
def test_each_list(report, title, lines):
    assert _section(report, title)[:len(lines)] == lines


def test_a_streak_is_broken_by_a_year_without(snapshot):
    for year in (2020, 2021, 2023):
        snapshot.award(year, "soty", ["IVE - A"], winners=["IVE - A"])

    text = AllTime(load_awards(snapshot.folder)).text()

    assert _section(text, "Most Consecutive Years With a Win") == ["2 - IVE (2020-2021)"]


def test_the_command_prints_and_saves_the_stats(snapshot, tmp_path, monkeypatch, capsys):
    snapshot.award(2021, "soty", ["IVE - A", "XG - B"], winners=["IVE - A"])
    monkeypatch.setattr(hma_all_time, "OUTPUT_DIR", tmp_path / "output")

    assert main(["--snapshot", str(snapshot.folder), "--own"]) == 0

    saved = (tmp_path / "output" / "hma_all_time_2021_own.md").read_text(encoding="utf-8")
    assert saved.startswith("**Most Daesang Nominations**\n1 - IVE\n1 - XG\n")
    assert saved in capsys.readouterr().out


def test_without_a_snapshot_it_says_what_to_run(tmp_path, capsys):
    assert main(["--snapshot", str(tmp_path)]) == 1

    assert "make stats-snapshot" in capsys.readouterr().err
