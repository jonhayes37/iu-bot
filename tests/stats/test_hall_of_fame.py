"""Tests for the Hall of Fame nominations ranking."""

import pytest

from stats.hall_of_fame import (
    HallOfFameFileError, Nominee, Tally, build_report, load_inductees, main, parse_nominations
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


def test_the_bot_schema_gives_the_inductees():
    inductees = load_inductees()

    assert inductees["bigbang"] == "Hall of Fame 2021"
    assert inductees["iu"] == "Hall of Fame 2022, Lifetime Achievement 2020"


def test_no_schema_means_no_inductees(tmp_path):
    assert not load_inductees(tmp_path / "missing.sql")


def test_the_report_lists_singles_apart_and_flags_inductees(list_file):
    path = list_file(EXPORT, name="hall_of_fame_2026.txt")

    text = build_report(path, inductees={"bigbang": "Hall of Fame 2021"}).text()

    assert text.startswith("HALLYU HALL OF FAME 2026 NOMINATIONS")
    assert "Nominated by one member (3), A-Z" in text
    assert "  - Big Bang (Hall of Fame 2021)" in text
    assert "  - Lee Soo-Man / Lee SooMan" in text
    assert "  - Beast/Highlight  <>  Highlight" in text


def test_main_saves_the_report(list_file, tmp_path, capsys):
    path = list_file(EXPORT, name="hall_of_fame_2026.txt")

    assert main([str(path), "--out-dir", str(tmp_path / "out")]) == 0

    assert (tmp_path / "out" / "hall_of_fame_2026_tally.txt").exists()
    assert "Nominated by 2+ members (4)" in capsys.readouterr().out


def test_main_reports_a_bad_file(list_file, tmp_path, capsys):
    assert main([str(list_file("EXO\n")), "--out-dir", str(tmp_path)]) == 1

    assert "before any '--- member ---' header" in capsys.readouterr().err
