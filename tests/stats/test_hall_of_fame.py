"""Tests for the Hall of Fame nominations ranking."""

import pytest

from stats.common.database import load_inductees
from stats.hall_of_fame import (
    HallOfFameFileError, Nominee, Tally, build_report, inductees_by_key, main, parse_nominations
)

EXPORT = """
--- Alice ---
Wonder Girls, EXO; Big Bang
1. f(x)
- Beast/Highlight

--- Bob ---
Exo
Lee Soo-Man
F(X)
Highlight
exo

--- Cara ---
Lee SooMan
Wonder Girls
"""


def test_reads_one_or_several_nominees_a_line_without_list_markers():
    nominations = parse_nominations(EXPORT)

    assert nominations["Alice"] == ["Wonder Girls", "EXO", "Big Bang", "f(x)", "Beast/Highlight"]
    assert nominations["Cara"] == ["Lee SooMan", "Wonder Girls"]


def test_a_file_that_is_not_the_export_lists_every_problem():
    with pytest.raises(HallOfFameFileError) as raised:
        parse_nominations("EXO\n--- A ---\nIU\n--- A ---\n")

    assert "line 1: a nomination before any '--- member ---' header: EXO" in str(raised.value)
    assert "line 4: A appears twice" in str(raised.value)


def test_counts_each_member_once_and_ranks_by_members():
    tally = Tally(parse_nominations(EXPORT))

    assert tally.ranked() == [Nominee("EXO", 2), Nominee("f(x)", 2), Nominee("Lee Soo-Man", 2),
                              Nominee("Wonder Girls", 2)]
    assert [n.name for n in tally.singles()] == ["Beast/Highlight", "Big Bang", "Highlight"]
    assert tally.repeats == [("Bob", "exo")]


def test_flags_names_inside_each_other_and_lookalikes():
    tally = Tally({"A": ["Beast/Highlight", "TVXQ"], "B": ["Highlight", "TVXQ!"], "C": ["Apink", "Apinkk", "IU"]})

    assert ("Beast/Highlight", "Highlight") in tally.near_matches()
    assert ("Apink", "Apinkk") in tally.near_matches()
    assert not any("IU" in pair for pair in tally.near_matches())


def test_the_snapshot_gives_the_inductees(snapshot):
    snapshot.induct("hall_of_famers", "Bigbang", 2021)
    snapshot.induct("hall_of_famers", "IU", 2022)
    snapshot.induct("lifetime_achievers", "IU", 2020)

    assert inductees_by_key(load_inductees(snapshot.folder)) == {
        "bigbang": "Hall of Fame 2021", "iu": "Hall of Fame 2022, Lifetime Achievement 2020"}


def test_the_report_lists_singles_apart_and_flags_inductees(list_file):
    path = list_file(EXPORT, name="hall_of_fame_2026.txt")

    text = build_report(path, inductees={"bigbang": "Hall of Fame 2021"}).text()

    assert text.startswith("HALLYU HALL OF FAME 2026 NOMINATIONS")
    assert "Nominated by one member (3), A-Z" in text
    assert "  - Big Bang (Hall of Fame 2021)" in text
    assert "  - Lee Soo-Man / Lee SooMan" in text
    assert "  - Beast/Highlight  <>  Highlight" in text


def test_main_saves_the_report_and_flags_who_the_snapshot_says_is_in(list_file, tmp_path, snapshot, capsys):
    path = list_file(EXPORT, name="hall_of_fame_2026.txt")
    snapshot.induct("hall_of_famers", "Wonder Girls", 2026)

    assert main([str(path), "--out-dir", str(tmp_path / "out"), "--snapshot", str(snapshot.folder)]) == 0

    assert (tmp_path / "out" / "hall_of_fame_2026_tally.txt").exists()
    printed = capsys.readouterr().out
    assert "Nominated by 2+ members (4)" in printed
    assert "  - Wonder Girls (Hall of Fame 2026)" in printed


def test_main_reports_a_bad_file(list_file, tmp_path, snapshot, capsys):
    assert main([str(list_file("EXO\n")), "--out-dir", str(tmp_path), "--snapshot", str(snapshot.folder)]) == 1

    assert "before any '--- member ---' header" in capsys.readouterr().err


def test_main_says_how_to_get_a_missing_snapshot(list_file, tmp_path, capsys):
    assert main([str(list_file(EXPORT)), "--out-dir", str(tmp_path), "--snapshot", str(tmp_path / "none")]) == 1

    assert "Run `make db-snapshot` first" in capsys.readouterr().err
