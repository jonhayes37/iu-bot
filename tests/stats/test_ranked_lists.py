"""The Top 100, Top 15 So Far and All-Time Top 15 reports."""

import random
from pathlib import Path

import pytest
from testsupport.stats_lists import export, table_rows

from stats.common.parsing import ListFileError
from stats.ranked_lists import FORMATS, ListFormat, RankedListReport, main, year_of

SAMPLES = Path(__file__).resolve().parents[2] / "stats" / "data"
# A fictional Top 25 export kept for the tests, so new files in stats/data don't change them
TOP_100_SAMPLE = Path(__file__).resolve().parent / "testdata" / "top_25_2024.txt"
TOP_3 = ListFormat("Top 3 ({year})", ranked=3, cutoff=2, ranking_rows=4)


def build(fmt, path, tmp_path, seed=1):
    return RankedListReport(fmt, path, seed).build(tmp_path / "out").text()


def section(text, title):
    """One section of the report, from its title to the next."""
    after = text.split(f"\n\n\n{title}\n", 1)[1]
    return after.split("\n\n\n", 1)[0]


def test_year_of():
    assert year_of(Path("mid_year_2026_stats.txt")) == "2026"
    assert year_of(Path("lists.txt")) == ""


class TestPointsRanking:
    """The points ranking and its tiebreaks."""

    def test_ties_go_to_the_most_firsts_then_the_most_picks(self, list_file, tmp_path):
        # All on 4 points. A: 3 + 1, with a #1. B: 1 + 2 + 1, three picks. C: 2 + 2, two picks.
        path = list_file(export(("Jo", ["X // A", "X // C", "X // B"]), ("Sam", ["X // P", "X // C", "X // A"]),
                                ("Al", ["X // Q", "X // B", "X // R"]), ("Bo", ["X // S", "X // T", "X // B"])))

        ranking = section(build(TOP_3, path, tmp_path), "Top 2 songs by points")

        rows = [row[:2] for row in table_rows(ranking) if len(row) > 1 and row[1].startswith("X // ")]
        assert rows[:3] == [["1", "X // A"], ["2", "X // B"], ["3", "X // C"]]

    def test_a_draw_across_the_cutoff_is_flagged(self, list_file, tmp_path):
        path = list_file(export(("Jo", ["X // A", "Y // B", "Z // C"]), ("Sam", ["X // D", "Y // E", "Z // F"])))

        text = build(TOP_3, path, tmp_path, seed=5)

        notes = section(text, "Data notes")
        assert "Places in the top 2 decided by the random draw (seed 5; add --seed 5 to repeat it): 1-2" in notes
        assert "The draw decided the Top 2 cutoff" not in notes
        assert "---- 2 make the video; the rest just missed out ----" in text

    def test_the_cutoff_draw_names_who_made_it(self, list_file, tmp_path):
        path = list_file(export(("Jo", ["X // A", "Y // B", "Z // C"]), ("Sam", ["X // A", "Y // E", "Z // F"])))

        notes = section(build(TOP_3, path, tmp_path), "Data notes")

        assert "Places in the top 2 decided by the random draw" in notes
        assert "⚠️ The draw decided the Top 2 cutoff:" in notes
        assert "(all level on points, #1s and picks)" in notes

    def test_the_same_seed_gives_the_same_report(self, list_file, tmp_path):
        path = list_file(export(*((name, ["X // A", "Y // B", "Z // C"][::step]) for name, step in
                                  (("Jo", 1), ("Sam", -1), ("Al", 1), ("Bo", -1)))))

        assert build(TOP_3, path, tmp_path, seed=9) == build(TOP_3, path, tmp_path, seed=9)


def test_the_all_time_ranking_is_of_artists(list_file, tmp_path):
    path = list_file(export(("Jo", ["Loona // Butterfly", "IVE // Baddie"] + [f"X{i} // s" for i in range(13)]),
                            ("Sam", ["Loona // Favorite", "Loona // New"] + [f"Y{i} // s" for i in range(13)])),
                     name="all_time_2026_stats.txt")

    text = build(FORMATS["all_time"], path, tmp_path)

    assert text.startswith("ALL-TIME TOP 15 (2026)")
    assert ["1", "Loona", "44", "2", "3", "3"] in table_rows(section(text, "Top artists by points"))
    assert "Butterfly (Jo), Favorite (Sam)" in section(text, "Most #1 picks")
    assert "Closest lists" not in text


def test_the_mid_year_report_has_every_section_and_a_chart(list_file, tmp_path):
    lists = [(name, [f"A{(i + n) % 20} // S{(i + n) % 20}" for i in range(16)]) for n, name in enumerate("JSAB")]
    path = list_file(export(*lists), name="mid_year_2026_stats.txt")

    text = build(FORMATS["mid_year"], path, tmp_path)

    for title in ("Top 15 songs by points", "Artists by points in the Top 15",
                  "Most #1 picks", "Most picked songs", "Most picked artists",
                  "Closest lists", "Closest lists, by position", "Closest to the overall Top 15", "Chart",
                  "Data notes"):
        assert f"\n{title}\n" in text
    assert "(honourable mentions count as picks)" in text
    assert (tmp_path / "out" / "mid_year_2026_stats_chart.png").exists()


class TestPicksInTheOverallTop:
    """How many of each member's picks made a video longer than one list."""

    def test_members_are_ranked_by_picks_that_made_it(self, list_file, tmp_path):
        # A (4 points), D (2, with a #1) and B (2) make the Top 3; C (1) misses
        path = list_file(export(("Jo", ["X // A", "X // B"]), ("Sam", ["X // A", "X // C"]),
                                ("Al", ["X // D", "X // B"])))

        text = build(ListFormat("Top 2 ({year})", ranked=2, cutoff=3), path, tmp_path)

        lines = section(text, "Picks in the overall Top 3")
        assert "How many of each member's 2 ranked picks made the Top 3." in lines
        assert table_rows(lines)[-3:] == [["1", "Al", "2", "100%"], ["1", "Jo", "2", "100%"],
                                          ["3", "Sam", "1", "50%"]]

    def test_left_out_when_the_video_is_no_longer_than_a_list(self, list_file, tmp_path):
        path = list_file(export(("Jo", ["X // A", "Y // B", "Z // C"]), ("Sam", ["X // A", "Y // E", "Z // F"])))

        assert "Picks in the overall" not in build(TOP_3, path, tmp_path)


class TestArtistsByPointsInTheVideo:
    """Artists scored by their songs' places in the video, #1 worth the cutoff in points."""

    FORMAT = ListFormat("Top 2 ({year})", ranked=2, cutoff=4, artist_chart=True)

    def test_an_artists_songs_are_added_up(self, list_file, tmp_path):
        # The ranking: X // A (6 pts), Y // C (3, a #1), X // B (3), Z // E (2), then Y // D (1) misses the cutoff
        path = list_file(export(("Jo", ["X // A", "X // B"]), ("Sam", ["X // A", "Y // C"]),
                                ("Al", ["Y // C", "X // B"]), ("Bo", ["X // A", "Y // D"]),
                                ("Cy", ["Z // E", "X // B"])))

        lines = section(build(self.FORMAT, path, tmp_path), "Artists by points in the Top 4")

        assert "Each song scores 4 points at #1 down to 1 at #4; an artist's points are their songs' added together." \
            in lines
        assert table_rows(lines)[-3:] == [["1", "X", "6", "A (4), B (2)"], ["2", "Y", "3", "C (3)"],
                                          ["3", "Z", "1", "E (1)"]]

    def test_level_artists_share_a_place_in_name_order(self, list_file, tmp_path):
        # The ranking: Z // W, C // U, then b // S and b // T (3 + 1 for C, 2 + 1 for b whichever way the draw goes)
        path = list_file(export(("Jo", ["Z // W", "C // U"]), ("Sam", ["Z // W", "b // S"]),
                                ("Al", ["C // U", "b // T"])))

        rows = table_rows(section(build(self.FORMAT, path, tmp_path), "Artists by points in the Top 4"))

        assert [row[:3] for row in rows[-3:]] == [["1", "Z", "4"], ["2", "b", "3"], ["2", "C", "3"]]

    def test_a_song_without_an_artist_isnt_counted(self, list_file, tmp_path):
        path = list_file(export(("Jo", ["No artist", "X // A"]), ("Sam", ["No artist", "X // A"])))

        rows = table_rows(section(build(self.FORMAT, path, tmp_path), "Artists by points in the Top 4"))

        assert rows[-3][:2] == ["#", "Artist"]  # one row: the song at #1 has no artist
        assert rows[-1] == ["1", "X", "3", "A (3)"]

    def test_every_place_in_the_top_100_is_counted_once(self, tmp_path):
        # Every song in the sample's Top 100 has an artist, so the artists share all 100 + 99 + ... + 1 points
        text = build(FORMATS["top_100"], TOP_100_SAMPLE, tmp_path)

        rows = [row for row in table_rows(section(text, "Artists by points in the Top 100")) if row[0].isdigit()]
        assert sum(int(row[2]) for row in rows) == 5050
        assert sum(len(row[3].split("), ")) for row in rows) == 100
        assert ["13", "Starlight & NOVA", "93", "Twin Flame (93)"] in rows  # a collaboration is its own credit

    def test_the_top_100_and_top_15_so_far_have_it_but_not_all_time(self, list_file, tmp_path):
        assert FORMATS["top_100"].artist_chart and FORMATS["mid_year"].artist_chart
        assert not FORMATS["all_time"].artist_chart  # it ranks artists already, and has no song chart
        path = list_file(export(("Jo", ["X // A", "Y // B", "Z // C"])))

        assert "Artists by points" not in build(TOP_3, path, tmp_path)


def test_a_list_with_the_wrong_count_is_refused(list_file):
    path = list_file(export(("Jo", ["A // a"])))

    with pytest.raises(ListFileError, match="Jo: 1 picks, expected 16"):
        RankedListReport(FORMATS["mid_year"], path, 1)


class TestMain:
    """Running it from the command line."""

    def test_writes_the_report(self, list_file, tmp_path, capsys):
        path = list_file(export(("Jo", ["X // A", "Y // B", "Z // C"])))
        fmt = ListFormat("T", ranked=3)

        with pytest.MonkeyPatch.context() as patch:
            patch.setitem(FORMATS, "tiny", fmt)
            assert main(["tiny", str(path), "--out-dir", str(tmp_path / "out")]) == 0

        assert (tmp_path / "out" / "event_2026_stats_report.txt").exists()
        assert "Data notes" in capsys.readouterr().out

    def test_a_bad_file_is_reported(self, tmp_path, capsys):
        assert main(["mid_year", str(tmp_path / "missing.txt"), "--seed", "3"]) == 1

        assert capsys.readouterr().err.startswith("Error:")


@pytest.mark.parametrize("fmt, path", [
    ("top_100", TOP_100_SAMPLE),
    ("mid_year", SAMPLES / "mid_year" / "mid_year_2026_stats.txt"),
    ("all_time", SAMPLES / "all_time" / "all_time_2026_stats.txt"),
])
def test_the_sample_exports_are_read_without_problems(fmt, path, tmp_path):
    text = RankedListReport(FORMATS[fmt], path, random.Random(0).randrange(100)).build(tmp_path).text()

    assert "Couldn't find a clear spot" not in text


class TestChecksAndRawListings:
    """The sections at the end of the report for finding typos and mismatched picks."""

    LISTS = [("J", ["IVE // Odd", "Hearts2Hearts // RUDE!", "tripleS // Sad Girls Schemin"]),
             ("S", ["Gaeul // Odd", "Heart2Hearts // RUDE!", "tripleS // Sad Girl Schemin"]),
             ("A", ["IVE // BANG BANG", "Jiwon // Call Me Up", "Huh Jiwon // Call Me Up"])]

    def report(self, list_file, tmp_path):
        return build(TOP_3, list_file(export(*self.LISTS), name="top_3_2026.txt"), tmp_path)

    def test_the_same_title_under_different_artists_is_flagged(self, list_file, tmp_path):
        text = section(self.report(list_file, tmp_path), "Check: same title under different artists")

        assert "IVE // Odd (1), Gaeul // Odd (1)" in text
        assert "Jiwon // Call Me Up (1), Huh Jiwon // Call Me Up (1)" in text

    def test_similar_artist_names_are_flagged(self, list_file, tmp_path):
        text = section(self.report(list_file, tmp_path), "Check: similar artist names")

        assert "Heart2Hearts (1)  <>  Hearts2Hearts (1)" in text
        assert "Huh Jiwon (1)  <>  Jiwon (1)" in text
        assert "IVE" not in text

    def test_similar_titles_by_one_artist_are_flagged(self, list_file, tmp_path):
        text = section(self.report(list_file, tmp_path), "Check: similar titles by one artist")

        assert "tripleS // Sad Girls Schemin (1), tripleS // Sad Girl Schemin (1)" in text

    def test_nothing_to_flag_says_so(self, list_file, tmp_path):
        path = list_file(export(("J", ["A // One", "B // Two", "C // Three"])), name="top_3_2026.txt")

        text = build(TOP_3, path, tmp_path)

        for title in ("Check: same title under different artists", "Check: similar artist names",
                      "Check: similar titles by one artist"):
            assert section(text, title).endswith("(none)")

    def test_every_artist_and_song_is_listed_including_single_picks(self, list_file, tmp_path):
        text = self.report(list_file, tmp_path)

        by_songs = section(text, "Raw: every artist by unique songs")
        assert "IVE" in by_songs and "BANG BANG (1), Odd (1)" in by_songs
        assert "Gaeul // Odd" in section(text, "Raw: every song by picks")
        rows = [r for r in table_rows(section(text, "Raw: every artist by total picks")) if not r[0].startswith("-")]
        assert rows[0] == ["Artist", "Picks", "Songs", "Members"]
        assert rows[1][:2] == ["IVE", "2"]


class TestFileForTheBot:
    """The final ranking, for /top-100-set."""

    FORMAT = ListFormat("Top 3 ({year})", ranked=3, cutoff=2, upload_file=True)
    LISTS = export(("Jo", ["IVE // Odd", "XG // Gala", "BTS // Swim"]))

    def test_it_has_the_songs_in_the_video_with_their_points(self, list_file, tmp_path):
        text = build(self.FORMAT, list_file(self.LISTS, name="top_3_2026.txt"), tmp_path)

        path = tmp_path / "out" / "top_100_2026.txt"
        assert path.read_text(encoding="utf-8") == "1. IVE // Odd | 3\n2. XG // Gala | 2\n"
        assert f"Saved to {path}." in section(text, "File for /top-100-set")

    def test_one_that_is_already_there_is_left_alone(self, list_file, tmp_path):
        path = tmp_path / "out" / "top_100_2026.txt"
        path.parent.mkdir()
        path.write_text("with groups added", encoding="utf-8")

        text = build(self.FORMAT, list_file(self.LISTS, name="top_3_2026.txt"), tmp_path)

        assert path.read_text(encoding="utf-8") == "with groups added"
        assert "it was left alone" in section(text, "File for /top-100-set")
