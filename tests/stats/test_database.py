"""Reading the database snapshot. The databases are made from the bot's real schema files."""

import sqlite3

import pytest

from stats.common.database import SnapshotMissingError, load_awards


def test_an_award_has_its_nominees_artists_winner_and_ballots(snapshot):
    snapshot.award(2021, "best_dance_cover", ["Yeji (Itzy) - River", "IVE - Genie", "XG - Gala"],
                   winners=["Yeji (Itzy) - River"], tiebreak="Most 1st choices",
                   ballots=[("Yeji (Itzy) - River", "IVE - Genie", None),
                            ("Yeji (Itzy) - River", "XG - Gala", "IVE - Genie")])

    award = load_awards(snapshot.folder)[0]

    assert (award.year, award.name, award.family, award.ballots) == (2021, "Best Dance Cover", "bonsang", 2)
    assert award.tiebreak == "Most 1st choices"
    assert len(award.winners) == 1
    yeji = award.winners[0]
    assert (yeji.credited, yeji.related, yeji.places, yeji.points) == (("Yeji",), ("Itzy",), [2, 0, 0], 6)
    ive = next(nominee for nominee in award.nominees if nominee.name == "IVE - Genie")
    assert (ive.won, ive.places, ive.points) == (False, [0, 1, 1], 3)


def test_awards_without_a_winner_yet_and_labels_are_left_out(snapshot):
    snapshot.award(2026, "soty", ["IVE - HEYA"], winners=[])
    snapshot.award(2022, "least_bad_label", ["P Nation"], winners=["P Nation"])

    assert not load_awards(snapshot.folder)


def test_ballots_for_an_award_that_is_left_out_are_ignored(snapshot):
    snapshot.award(2026, "soty", ["IVE - HEYA"], winners=[], ballots=[("IVE - HEYA", None, None)])

    assert not load_awards(snapshot.folder)


def test_no_snapshot(tmp_path):
    with pytest.raises(SnapshotMissingError, match="Run `make stats-snapshot` first"):
        load_awards(tmp_path)


def test_a_snapshot_from_before_the_artists_table(snapshot):
    with sqlite3.connect(snapshot.folder / "hmas.db") as conn:
        conn.execute("DROP TABLE hma_nominee_artists")
    conn.close()

    with pytest.raises(SnapshotMissingError, match="for a new one"):
        load_awards(snapshot.folder)
