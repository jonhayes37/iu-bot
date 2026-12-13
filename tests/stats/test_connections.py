"""The taste connections report and its three charts."""

from pathlib import Path

import pytest
from matplotlib.image import imread
from testsupport.stats_lists import export, table_rows

from stats.common.network import connect
from stats.common.network_charts import (_a, _inside, _ink_on, _ramp_colour, _song_label_style, _spread, _target_angles,
                                         consensus_target, overlap_matrix, ring_step, shared_songs_map, song_size,
                                         target_radius, taste_network)
from stats.connections import build_report, main

# A fictional Top 25 export kept for the tests, so new files in stats/data don't change them
SAMPLE = Path(__file__).resolve().parent / "testdata" / "top_25_2024.txt"
MID_YEAR_SAMPLE = Path(__file__).resolve().parents[2] / "stats" / "data" / "mid_year" / "mid_year_2026_stats.txt"
CHARTS = ("taste_network", "shared_songs_map", "overlap_matrix", "consensus_target",
          "artist_network", "shared_artists_map", "artist_overlap_matrix")


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


@pytest.fixture(name="sample_report", scope="module")
def make_sample_report(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    return build_report("top_100", SAMPLE, out).text(), out


def test_the_sample_report_has_every_section(sample_report):
    text, _ = sample_report

    assert text.startswith("TASTE CONNECTIONS: TOP 25 SONGS OF 2024")
    assert "8 members, 28 pairs: 27 pairs share at least one song, 1 share none" in text
    for title in ("Taste groups", "Songs that bridge the groups", "Strongest connections",
                  "Each member's connections", "Charts", "Data notes"):
        assert f"\n{title}\n" in text
    assert "Couldn't find a clear spot" not in text


def test_the_strongest_pair_comes_first(sample_report):
    text, _ = sample_report

    rows = table_rows(text.split("\nStrongest connections\n", 1)[1].split("\n\n\n", 1)[0])[4:]
    assert {tuple(sorted(row[0].split(" ↔ "))) for row in rows[:4]} == {
        ("Dee", "Hal"), ("Dee", "Fin"), ("Bo", "Dee"), ("Ari", "Fin")}  # the four pairs sharing 8 songs
    assert [row[1] for row in rows[:5]] == ["8", "8", "8", "8", "7"]


def test_the_sample_charts_are_saved(sample_report):
    _, out = sample_report

    for chart in CHARTS:
        assert (out / f"top_25_2024_{chart}.png").read_bytes().startswith(b"\x89PNG")


def test_the_mid_year_sample_works_too(tmp_path):
    # 15 ranked picks plus an honourable mention, and a member name with emoji the charts can't draw
    text = build_report("mid_year", MID_YEAR_SAMPLE, tmp_path).text()

    assert text.startswith("TASTE CONNECTIONS: TOP 15 SONGS OF 2026 SO FAR")
    assert "14 members, 91 pairs" in text
    assert "Couldn't find a clear spot" not in text
    for chart in CHARTS:
        assert (tmp_path / f"mid_year_2026_stats_{chart}.png").read_bytes().startswith(b"\x89PNG")


def test_the_matrix_widens_for_long_names(tmp_path):
    def width(name):
        connections = connect({"a": ["1", "2"], name: ["1", "3"], "c": ["2", "3"]})
        path = overlap_matrix(connections, title="T", path=tmp_path / f"{len(name)}.png")
        return imread(path).shape[1]

    assert width("a much, much longer member name than usual") > width("b")


def test_labels_are_clear_of_each_other_and_the_dots(tmp_path):
    lists = {f"m{i}": [f"s{(i * 3 + j) % 30}" for j in range(10)] for i in range(12)}
    connections = connect(lists)

    for result in (taste_network(connections, title="T", path=tmp_path / "net.png"),
                   shared_songs_map(connections, str, title="T", path=tmp_path / "map.png")):
        boxes = result.label_boxes
        assert not result.crowded
        assert not any(_overlap(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
        assert not any(_overlap(label, dot) for label in boxes for dot in result.dot_boxes)


def test_charts_for_members_who_share_nothing(tmp_path):
    connections = connect({"a": ["1"], "b": ["2"]})

    assert taste_network(connections, title="T", path=tmp_path / "n.png").path.exists()
    assert not shared_songs_map(connections, str, title="T", path=tmp_path / "m.png").label_boxes
    assert overlap_matrix(connections, title="T", path=tmp_path / "x.png").exists()


def test_a_report_for_a_small_file(list_file, tmp_path):
    lists = [(name, [f"A{(i + n) % 30} // S{(i + n) % 30}" for i in range(25)]) for n, name in enumerate("JSABC")]
    lists.append(("Loner", [f"L{i} // Only Mine {i}" for i in range(25)]))
    path = list_file(export(*lists), name="top_25_2026.txt")

    text = build_report("top_100", path, tmp_path).text()

    assert "6 members, 15 pairs" in text
    assert "In no group: Loner" in text
    # Neighbouring lists share 24 songs; level pairs are listed by name
    assert table_rows(text.split("\nStrongest connections\n", 1)[1])[4][:2] == ["A ↔ B", "24"]


def test_a_report_where_nobody_shares_a_song(list_file, tmp_path):
    path = list_file(export(*((name, [f"{name} // Song {i}" for i in range(25)]) for name in "JS")))

    text = build_report("top_100", path, tmp_path).text()

    assert "No groups: nobody shares a song." in text
    assert "2 members, 1 pairs: 0 pairs share at least one song, 1 share none" in text


def test_spread_keeps_nodes_apart_and_leaves_fixed_ones():
    pos = _spread({"a": (0.0, 0.0), "b": (0.0, 0.0), "fixed": (0.05, 0.0)}, ["a", "b"], min_distance=0.1)

    assert pos["fixed"] == (0.05, 0.0)
    assert abs(pos["a"][0] - pos["b"][0]) + abs(pos["a"][1] - pos["b"][1]) >= 0.099


def test_inside_pulls_a_point_onto_the_circle():
    assert _inside((0.3, 0.4), 1.0) == (0.3, 0.4)
    assert _inside((3.0, 4.0), 1.0) == pytest.approx((0.6, 0.8))


def test_the_ramp_runs_light_to_dark_and_text_stays_readable():
    assert _ramp_colour(1, 1) == "#cde2fb"
    light, dark = _ramp_colour(1, 10), _ramp_colour(10, 10)
    assert sum(light[:3]) > sum(dark[:3])
    assert _ink_on(light) == "#0b0b0b"
    assert _ink_on(dark) == "#ffffff"


def test_main(tmp_path, capsys):
    assert main(["top_100", str(SAMPLE), "--out-dir", str(tmp_path)]) == 0
    assert (tmp_path / "top_25_2024_connections_report.txt").exists()
    assert main(["top_100", str(tmp_path / "missing.txt")]) == 1
    assert "Error:" in capsys.readouterr().err


def test_bigger_songs_grow_fast_and_get_bolder_labels():
    assert song_size(7) / song_size(3) == pytest.approx((7 / 3) ** 2)  # the diameter grows with the count
    assert not _song_label_style(3)
    assert _song_label_style(4) == {"fontsize": 7.5}
    assert _song_label_style(5) == {"fontsize": 8.5, "fontweight": "bold"}


def test_spread_keeps_big_dots_their_own_room():
    pos = _spread({"big": (0.0, 0.0), "small": (0.01, 0.0)}, ["big", "small"], min_distance=0.01,
                  radii={"big": 0.1, "small": 0.02})

    assert abs(pos["big"][0] - pos["small"][0]) >= 0.119


def test_the_community_table_ranks_members_by_songs_shared(sample_report):
    text, _ = sample_report

    rows = table_rows(text.split("\nClosest to the community Top 25\n", 1)[1].split("\n\n\n", 1)[0])
    assert rows[4][:2] == ["1", "Dee"] and rows[4][3] == "11"
    assert rows[-1][:2] == ["8", "Cam"] and rows[-1][3] == "6"


def test_target_rings():
    assert target_radius(25, 25) == pytest.approx(0.22)  # every song shared: the centre's edge
    assert target_radius(0, 25) == pytest.approx(1.0)  # none: the outer ring
    assert target_radius(10, 25) < target_radius(5, 25)
    assert (ring_step(25), ring_step(15), ring_step(3)) == (5, 3, 1)


def test_each_group_gets_its_own_slice_closest_first():
    lists = {"a": ["1", "2", "3"], "b": ["1", "2", "4"], "x": ["7", "8", "9"], "y": ["7", "8", "6"], "solo": ["5"]}
    connections = connect(lists)
    shared = {"a": 1, "b": 3, "x": 2, "y": 0, "solo": 1}

    angles = _target_angles(connections, shared)
    clockwise = sorted(angles, key=lambda m: -angles[m])

    group_ab = next(g for g in connections.groups if "a" in g)
    first, second = (["b", "a"], ["x", "y"]) if clockwise[0] in group_ab else (["x", "y"], ["b", "a"])
    assert clockwise == first + second + ["solo"]  # a group's closest member comes first
    assert max(angles.values()) < 1.5708  # the top is left free for the ring labels


def test_target_labels_stay_clear(tmp_path):
    lists = {f"member {i}": [f"s{(i + j) % 20}" for j in range(15)] for i in range(16)}
    connections = connect(lists)
    shared = {m: i % 6 for i, m in enumerate(lists)}  # many members on the same few rings

    result = consensus_target(connections, shared, 15, title="T", path=tmp_path / "target.png")

    boxes = result.label_boxes
    assert len(boxes) == 16 and not result.crowded
    assert not any(_overlap(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert not any(_overlap(label, dot) for label in boxes for dot in result.dot_boxes)


def test_a_draw_at_the_top_n_cutoff_is_noted(list_file, tmp_path):
    # Everyone's picks are different, so all songs tie on points at each place: the cutoff is drawn
    lists = [(name, [f"{name}{i} // Song {i}" for i in range(25)]) for name in "JS"]
    path = list_file(export(*lists), name="top_25_2026.txt")

    text = build_report("top_100", path, tmp_path, seed=8).text()

    assert "were tied and decided by the random draw (seed 8; add --seed 8 to repeat it)" in text


def test_the_same_seed_gives_the_same_community_top_n(tmp_path):
    first = build_report("top_100", SAMPLE, tmp_path / "a", seed=3).text()
    again = build_report("top_100", SAMPLE, tmp_path / "b", seed=3).text()

    assert first.split("\nCharts\n", maxsplit=1)[0] == again.split("\nCharts\n", maxsplit=1)[0]


def _rows_after(text, title):
    """The table rows of one report section (after its underline, description and column headings)."""
    return table_rows(text.split(f"\n{title}\n", 1)[1].split("\n\n\n", 1)[0])[4:]


def test_members_who_like_the_same_artist_connect_without_sharing_a_song(list_file, tmp_path):
    lists = [("J", ["IVE // Rebel Heart", "NMIXX // KNOW ABOUT ME"] + [f"J{i} // Song {i}" for i in range(23)]),
             ("S", ["IVE // Attitude", "NMIXX // Blue Valentine"] + [f"S{i} // Song {i}" for i in range(23)]),
             ("Loner", [f"L{i} // Only Mine {i}" for i in range(25)])]
    path = list_file(export(*lists), name="top_25_2026.txt")

    text = build_report("top_100", path, tmp_path).text()

    assert "3 members, 3 pairs: 0 pairs share at least one song, 3 share none" in text
    assert "Matching by artist instead: 1 pairs share at least one artist, 1 of them no song" in text
    assert "No groups: nobody shares a song." in text
    assert "Group 1 (blue): J, S\n  2 of 2: IVE\n  2 of 2: NMIXX" in text
    assert _rows_after(text, "Strongest artist connections") == [["J ↔ S", "2", "IVE, NMIXX"]]
    assert _rows_after(text, "Connected by artist, not by song") == [["J ↔ S", "2", "IVE, NMIXX"]]
    for chart in ("artist_network", "shared_artists_map", "artist_overlap_matrix"):
        assert (tmp_path / f"top_25_2026_{chart}.png").read_bytes().startswith(b"\x89PNG")


def test_pairs_sharing_a_song_are_not_listed_as_connected_only_by_artist(list_file, tmp_path):
    lists = [(name, ["IVE // Rebel Heart"] + [f"{name}{i} // Song {i}" for i in range(24)]) for name in "JS"]
    path = list_file(export(*lists), name="top_25_2026.txt")

    text = build_report("top_100", path, tmp_path).text()

    assert "Matching by artist instead: 1 pairs share at least one artist, 0 of them no song" in text
    assert _rows_after(text, "Strongest artist connections") == [["J ↔ S", "1", "IVE"]]
    assert not _rows_after(text, "Connected by artist, not by song")


def test_picks_without_an_artist_never_connect_by_artist(list_file, tmp_path):
    lists = [(name, ["Untitled"] + [f"{name}{i} // Song {i}" for i in range(24)]) for name in "JS"]
    path = list_file(export(*lists), name="top_25_2026.txt")

    text = build_report("top_100", path, tmp_path).text()

    assert "2 members, 1 pairs: 1 pairs share at least one song, 0 share none" in text
    assert "Matching by artist instead: 0 pairs share at least one artist, 0 of them no song" in text
    assert "No groups: nobody shares an artist." in text


def test_the_charts_name_what_they_count():
    assert (_a("song"), _a("artist")) == ("a song", "an artist")
