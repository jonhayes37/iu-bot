"""The clip list for the honourable mentions video."""

import pytest
from testsupport.stats_lists import export, table_rows

from stats.common.parsing import ListFileError
from stats.honourable_mentions import TOP_100, HonourableMentionsReport, SeedNeededError, VideoFormat, main

# Top 5 lists, 2 honourable mentions each, a Top 2 video and 3 slots per member
SMALL = VideoFormat(ranked=5, honourable=2, cutoff=2, slots=3)
# A (10 points) and B (8) make the Top 2; everything else has 3 points or fewer
RANKED = export(("Jo", ["X // A", "X // B", "X // C", "X // D", "X // E"]),
                ("Sam", ["X // A", "X // B", "X // F", "X // G", "X // H"]))
SAM_HMS = ("Sam", ["Y // R", "Y // S"])


def build(list_file, hms: str, ranked: str = RANKED, seed: int | None = 1) -> str:
    top = list_file(ranked, "top_25_2026.txt")
    honourable = list_file(hms, "honourable_mentions_2026.txt")
    return HonourableMentionsReport(top, honourable, seed, SMALL).build().text()


def section(text: str, title: str) -> list[str]:
    """The lines of one section, after its title and underline."""
    after = text.split(f"\n\n\n{title}\n", 1)[1]
    return after.split("\n\n\n", 1)[0].splitlines()[1:]


def clips(text: str) -> list[str]:
    return section(text, "Clips")[1:]  # after "A to Z by artist."


def slots_of(text: str, member: str) -> str:
    return next(line for line in section(text, "By member") if line.startswith(f"{member}: "))


class TestSlots:
    """Honourable mentions first, topped up from the member's own list."""

    @pytest.mark.parametrize("hms, expected", [
        (["Y // P", "Y // Q"], "Jo: Y - P (HM), Y - Q (HM), X - C (#3)"),
        (["X // A", "Y // P"], "Jo: Y - P (HM), X - C (#3), X - D (#4)"),
        (["X // A", "X // B"], "Jo: X - C (#3), X - D (#4), X - E (#5)"),
    ], ids=["none in the top", "one in the top", "all in the top"])
    def test_honourable_mentions_in_the_top_are_replaced_by_the_next_pick_outside_it(self, list_file, hms,
                                                                                     expected):
        text = build(list_file, export(("Jo", hms), SAM_HMS))

        assert slots_of(text, "Jo") == expected

    def test_the_highest_pick_on_the_members_own_list_is_used(self, list_file):
        # H has more points overall (5) than G (3), but Sam ranked G higher
        ranked = export(("Jo", ["X // A", "X // B", "X // H", "X // D", "X // E"]),
                        ("Sam", ["X // A", "X // B", "X // G", "X // H", "X // F"]))

        text = build(list_file, export(("Jo", ["Y // P", "Y // Q"]), ("Sam", ["X // A", "Y // R"])), ranked)

        assert slots_of(text, "Sam") == "Sam: Y - R (HM), X - G (#3), X - H (#4)"

    def test_a_song_on_the_members_own_list_is_used_once_as_the_honourable_mention(self, list_file):
        text = build(list_file, export(("Jo", ["x // c", "Y // P"]), SAM_HMS))

        assert slots_of(text, "Jo") == "Jo: X - C (HM), Y - P (HM), X - D (#4)"
        assert "- Jo: honourable mention x // c is also on their Top 5; it's used once, as the honourable mention" \
               in section(text, "Data notes")

    def test_a_member_without_honourable_mentions_gets_every_slot_from_their_list(self, list_file):
        text = build(list_file, export(("Jo", ["Y // P", "Y // Q"])))

        assert slots_of(text, "Sam") == "Sam: X - F (#3), X - G (#4), X - H (#5)"
        assert "- Sam: no honourable mentions, so every slot comes from their Top 5" in section(text, "Data notes")

    def test_a_member_with_only_honourable_mentions_is_short_of_slots(self, list_file):
        text = build(list_file, export(("Jo", ["Y // P", "Y // Q"]), SAM_HMS, ("Kim", ["Y // T", "Y // U"])))

        assert slots_of(text, "Kim") == "Kim: Y - T (HM), Y - U (HM)"
        notes = section(text, "Data notes")
        assert "- Kim: honourable mentions but no Top 5 list" in notes
        assert "- Kim: only 2 of 3 slots filled (not enough picks outside the Top 2)" in notes


class TestClips:
    """One line per song, A to Z."""

    def test_each_clip_names_its_members_and_where_the_song_came_from(self, list_file):
        text = build(list_file, export(("Jo", ["Y // P", "Y // Q"]), SAM_HMS))

        assert clips(text) == ["X - C: Jo (#3)", "X - F: Sam (#3)", "Y - P: Jo (HM)", "Y - Q: Jo (HM)",
                               "Y - R: Sam (HM)", "Y - S: Sam (HM)"]
        assert "2 members, 6 slots, 6 clips (0 shared by more than one member)" in text

    def test_a_song_in_several_members_slots_is_one_clip_crediting_them_all(self, list_file):
        # Sam's honourable mention C is Jo's #3, and both picked P however it was typed
        text = build(list_file, export(("Jo", ["Y // P", "Y // Q"]), ("Sam", ["X // C", "y // p"])))

        assert "X - C: Jo (#3), Sam (HM)" in clips(text)
        assert "Y - P: Jo (HM), Sam (HM)" in clips(text)
        assert "2 members, 6 slots, 4 clips (2 shared by more than one member)" in text

    def test_clips_are_sorted_by_artist_ignoring_capitals(self, list_file):
        text = build(list_file, export(("Jo", ["zed // Z", "alpha // A"]), ("Sam", ["Beta // B", "Y // R"])))

        assert [line.split(":")[0] for line in clips(text)] == [
            "alpha - A", "Beta - B", "X - C", "X - F", "Y - R", "zed - Z"]

    def test_a_pick_without_an_artist_shows_just_its_title(self, list_file):
        text = build(list_file, export(("Jo", ["Untitled Song", "Y // Q"]), SAM_HMS))

        assert "Untitled Song: Jo (HM)" in clips(text)


class TestTheTop:
    """Which songs made the main video, and the honourable mentions that did."""

    def test_honourable_mentions_that_made_the_top_are_listed_with_their_place(self, list_file):
        text = build(list_file, export(("Jo", ["X // B", "Y // Q"]), ("Sam", ["X // A", "Y // R"])))

        rows = table_rows("\n".join(section(text, "Honourable mentions that made the Top 2")))
        assert rows[-2:] == [["Jo", "X - B", "2"], ["Sam", "X - A", "1"]]

    def test_none_made_the_top(self, list_file):
        text = build(list_file, export(("Jo", ["Y // P", "Y // Q"]), SAM_HMS))

        assert "(none)" in section(text, "Honourable mentions that made the Top 2")

    @pytest.mark.parametrize("seed, note", [
        (7, "* The random draw placed it, as in the Top 100 report."),
        (None, "* The random draw placed it; pass the Top 100 report's --seed for the same place."),
    ])
    def test_a_place_the_draw_decided_is_starred(self, list_file, seed, note):
        # A and B are level (9 points, one #1 and two picks each), both clear of the cutoff
        ranked = export(("Jo", ["X // A", "X // B", "X // C", "X // D", "X // E"]),
                        ("Sam", ["X // B", "X // A", "X // F", "X // G", "X // H"]))

        text = build(list_file, export(("Jo", ["X // A", "Y // Q"]), SAM_HMS), ranked, seed)

        lines = section(text, "Honourable mentions that made the Top 2")
        assert note in lines
        assert table_rows("\n".join(lines))[-1][2] in ("1*", "2*")

    def test_a_draw_at_the_cutoff_needs_the_seed(self, list_file):
        # A is clear; B and F are level for 2nd
        ranked = export(("Jo", ["X // A", "X // B", "X // C", "X // D", "X // E"]),
                        ("Sam", ["X // A", "X // F", "X // G", "X // H", "X // I"]))
        hms = export(("Jo", ["Y // P", "Y // Q"]), SAM_HMS)

        with pytest.raises(SeedNeededError, match="pass the --seed the Top 2 report used"):
            build(list_file, hms, ranked, seed=None)
        assert build(list_file, hms, ranked, seed=3) == build(list_file, hms, ranked, seed=3)

    def test_the_wrong_number_of_honourable_mentions_is_refused(self, list_file):
        with pytest.raises(ListFileError, match="Jo: 1 picks, expected 2"):
            build(list_file, export(("Jo", ["Y // P"]), SAM_HMS))


def full_lists(count: int, prefix: str, members: tuple[str, ...] = ("Jo", "Sam")) -> str:
    """Lists with nothing in common, so each place on them is a group of songs level on points."""
    return export(*((member, [f"{prefix} // {member} {i}" for i in range(count)]) for member in members))


class TestMain:
    """Running it from the command line."""

    def test_writes_the_clip_list(self, list_file, tmp_path, capsys):
        top = list_file(full_lists(TOP_100.ranked, "X"), "top_25_2026.txt")
        hms = list_file(full_lists(TOP_100.honourable, "Y"), "honourable_mentions_2026.txt")

        assert main([str(top), str(hms), "--out-dir", str(tmp_path / "out")]) == 0

        saved = (tmp_path / "out" / "honourable_mentions_2026_clips.txt").read_text(encoding="utf-8")
        assert saved.startswith("HONOURABLE MENTIONS 2026\n")
        assert "Y - Jo 0: Jo (HM)" in saved
        assert "Saved to" in capsys.readouterr().out

    @pytest.mark.parametrize("hm_text", [None, "--- Jo ---\n1. Y // P\n"], ids=["missing file", "too few"])
    def test_a_bad_file_is_an_error(self, list_file, tmp_path, capsys, hm_text):
        top = list_file(full_lists(TOP_100.ranked, "X"), "top_25_2026.txt")
        hms = list_file(hm_text, "hms.txt") if hm_text else tmp_path / "missing.txt"

        assert main([str(top), str(hms), "--out-dir", str(tmp_path / "out")]) == 1

        assert capsys.readouterr().err.startswith("Error: ")

    def test_a_draw_at_the_cutoff_without_a_seed_is_an_error(self, list_file, tmp_path, capsys):
        # Six lists with nothing in common: places 97-102 are six songs level on points, #1s and picks
        top = list_file(full_lists(TOP_100.ranked, "X", ("Jo", "Sam", "Al", "Bo", "Cy", "Di")), "top_25_2026.txt")
        hms = list_file(full_lists(TOP_100.honourable, "Y"), "honourable_mentions_2026.txt")

        assert main([str(top), str(hms), "--out-dir", str(tmp_path / "out")]) == 1

        assert "pass the --seed" in capsys.readouterr().err
