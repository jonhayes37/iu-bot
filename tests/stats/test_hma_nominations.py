"""Tests for the HMA nominations tally."""

import pytest

from stats.hma_nominations import (
    Category, ExportFileError, Nomination, Target, build_report, main, nominee_key, parse_export, status, tally
)

EXPORT = """
🏆 HallyU Music Awards - 2026 Nominations 🏆
==================================================

████ BONSANG ████

### Best Girl Group ###
- aespa (Submitted by ID: 1)
- Aespa (Submitted by ID: 2)
- KOL (Submitted by ID: 2)
- Kiss of Life (Submitted by ID: 3)
- XG (Submitted by ID: 3)
- aespa (Submitted by ID: 1)

--------------------------------------------------

████ DAESANG ████

### Song of the Year ###
- Yena Catch Catch (Submitted by ID: 1)
- YENA - Catch Catch (Submitted by ID: 2)
- KiiiKiii - Pop Off (Submitted by ID: 3)
- KiiKiii - Pop Off (Submitted by ID: 4)

--------------------------------------------------
"""


def _category(family: str, counts: dict[str, int]) -> Category:
    """A category where each nominee has the given number of different nominators."""
    category = Category(family, "Test")
    for name, members in counts.items():
        for user in range(members):
            category.add(Nomination(family, "Test", user, name))
    return category


def test_parses_every_nomination_with_its_family_category_and_member():
    nominations = parse_export(EXPORT)

    assert len(nominations) == 10
    assert nominations[0] == Nomination("Bonsang", "Best Girl Group", 1, "aespa")
    assert nominations[-1] == Nomination("Daesang", "Song of the Year", 4, "KiiKiii - Pop Off")


def test_a_file_that_is_not_the_export_lists_every_problem():
    with pytest.raises(ExportFileError) as raised:
        parse_export("- IVE (Submitted by ID: 1)\nsomething else\n### SOTY ###\n")

    message = str(raised.value)
    assert "line 1: a nomination before any category" in message
    assert "line 2: not understood" in message
    assert "line 3: category 'SOTY' comes before any award family" in message


@pytest.mark.parametrize("a, b", [
    ("IVE - Bang Bang", "ive // bang bang"),
    ("IVE - Bang Bang", "IVE Bang Bang"),
    ("NMIXX – Blue Valentine", "NMIXX - Blue Valentine"),
    ("i-dle", "(G)I-DLE"),
    ("KOL - Igloo", "Kiss of Life - Igloo"),
    ("H//PE Princess", "H//PE PRINCESS"),
])
def test_spellings_of_one_nominee_match(a, b):
    assert nominee_key(a) == nominee_key(b)


def test_each_member_counts_once_and_daesang_comes_first():
    categories = tally(parse_export(EXPORT))

    assert [c.name for c in categories] == ["Song of the Year", "Best Girl Group"]
    girl_groups = categories[1]
    assert [(n.name, n.members) for n in girl_groups.ranked()] == [("aespa", 2), ("KOL", 2)]
    assert [n.name for n in girl_groups.singles()] == ["XG"]
    assert girl_groups.repeats == ["aespa"]


def test_alike_nominees_are_flagged_for_a_check():
    song_of_the_year = tally(parse_export(EXPORT))[0]

    assert song_of_the_year.near_matches() == [("KiiiKiii - Pop Off", "KiiKiii - Pop Off")]


@pytest.mark.parametrize("counts, short, sentence", [
    ({f"G{i}": 2 for i in range(10)}, "ranked", "fills all 10 spots"),
    ({**{f"G{i}": 3 for i in range(9)}, "A": 2, "B": 2}, "ranked, tie at cut", "inside a tie at 2"),
    ({**{f"G{i}": 2 for i in range(4)}, **{f"S{i}": 1 for i in range(8)}}, "pick 6 of 8 singles",
     "To reach 10, pick 6 of the 8 single nominations"),
    ({**{f"G{i}": 2 for i in range(4)}, **{f"S{i}": 1 for i in range(4)}}, "pick 4 of 4 singles",
     "To reach 8, pick all of the 4 single nominations"),
    ({f"S{i}": 1 for i in range(12)}, "pick 10 of 12 singles", "there is no ranking"),
    ({"G": 2, "S1": 1, "S2": 1}, "short by 4", "below the minimum of 7"),
])
def test_status_says_how_far_the_ranking_goes(counts, short, sentence):
    result = status(_category("Bonsang", counts))

    assert result[0] == short
    assert sentence in result[1]


def test_targets_follow_the_family():
    assert _category("Daesang", {}).target == Target(13, 15)
    assert _category("Fun", {}).target == Target(7, 10)
    assert _category("Other", {}).target == Target(7, 10)


def test_the_report_marks_the_aim_and_lists_singles_apart(list_file):
    lines = [f"- G{i} (Submitted by ID: {user})" for i in range(11) for user in (1, 2)]
    path = list_file("████ BONSANG ████\n### Best Band ###\n" + "\n".join(lines) + "\n- Solo (Submitted by ID: 3)\n",
                     name="2026_hma_nominations.txt")

    text = build_report(path).text()

    assert text.startswith("HMA 2026 NOMINATIONS TALLY")
    assert "── aim of 10 reached ──" in text
    assert "Nominated by one member (1), A-Z:\n  - Solo" in text


def test_main_saves_the_report(list_file, tmp_path, capsys):
    path = list_file(EXPORT, name="2026_hma_nominations.txt")

    assert main([str(path), "--out-dir", str(tmp_path / "out")]) == 0

    assert (tmp_path / "out" / "2026_hma_nominations_tally.txt").exists()
    assert "Counted as one nominee" in capsys.readouterr().out


def test_main_reports_a_bad_file(list_file, tmp_path, capsys):
    path = list_file("nonsense\n")

    assert main([str(path), "--out-dir", str(tmp_path)]) == 1

    assert "not understood" in capsys.readouterr().err


def _cover_category(name: str, lines: list[tuple[int, str]]) -> Category:
    category = Category("Bonsang", name)
    for user, text in lines:
        category.add(Nomination("Bonsang", name, user, text))
    return category


def test_links_are_left_out_of_names_and_matching():
    category = _cover_category("Song of the Year", [
        (1, "P1Harmony // UNIQUE (https://youtu.be/m18dRRu9-V4)"),
        (2, "P1Harmony - Unique"),
        (3, "KickFlip – Dance The Night Away (TWICE) – https://www.youtube.com/watch?v=P5Yt4KvJnTY"),
    ])

    assert [(n.name, n.members) for n in category.nominees()] == [
        ("P1Harmony // UNIQUE", 2), ("KickFlip – Dance The Night Away (TWICE)", 1)]


def test_in_a_cover_category_one_video_is_one_nominee_however_it_was_named():
    category = _cover_category("Best Vocal Cover", [
        (1, "MiU - Twenty-Three https://www.youtube.com/watch?v=jQKTFv_0OK4"),
        (2, "MiU - 23 https://youtu.be/jQKTFv_0OK4?si=8A-C0zYkffbcQ3ES"),
        (3, "Fifty Fifty - Wish You Were Here (https://youtu.be/vJYWz7gvKzM?si=x)"),
    ])

    assert [(n.name, n.members) for n in category.nominees()] == [
        ("MiU - Twenty-Three", 2), ("Fifty Fifty - Wish You Were Here", 1)]


def test_outside_covers_one_video_can_be_several_nominees():
    category = _cover_category("Best Anime Hair", [
        (1, "Haru (XLOV) // Hush (https://youtu.be/ae9Xvl-eln8?t=106)"),
        (2, "Hyun (XLOV) // Hush (https://youtu.be/ae9Xvl-eln8?t=12)"),
    ])

    assert len(category.nominees()) == 2


def test_one_nominee_linked_to_different_videos_is_noted(list_file):
    path = list_file("""
        ████ BONSANG ████
        ### Best Dance Cover ###
        - KickFlip – Dance The Night Away (TWICE) – https://www.youtube.com/watch?v=P5Yt4KvJnTY (Submitted by ID: 1)
        - KickFlip // Dance The Night Away (TWICE) https://youtu.be/wRD6ySfK__4?si=6V5 (Submitted by ID: 2)
    """, name="2026_hma_nominations.txt")

    text = build_report(path).text()

    assert ("Best Dance Cover: KickFlip – Dance The Night Away (TWICE): "
            "https://youtu.be/P5Yt4KvJnTY, https://youtu.be/wRD6ySfK__4") in text
