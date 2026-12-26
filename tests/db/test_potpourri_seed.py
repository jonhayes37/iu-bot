"""Tests for db/potpourri_seed.py, the one-time K-Potpourri history. Delete them with it."""

import logging

import pytest

import main as main_module
from config import Database
from db import potpourri_seed
from db.potpourri import PastUse, get_event, get_past_uses, get_picks, get_unfinished_events, save_picks
from db.potpourri_seed import seed_potpourri_history

HALLYU, ALEXRANDIA = 904751089633615972, 453573453623328778
COUNTS = "SELECT (SELECT COUNT(*) FROM potpourri_events), (SELECT COUNT(*) FROM potpourri_playlist_videos)"


@pytest.fixture(name="seeded")
def _seeded(databases):
    databases(Database.POTPOURRI)
    seed_potpourri_history()


@pytest.mark.usefixtures("seeded")
class TestTheHistory:
    """What the seed adds."""

    def test_every_playlist_and_video_is_added(self, query):
        assert tuple(query(Database.POTPOURRI, COUNTS)[0]) == (37, 1548)

    def test_the_playlists_are_finished(self):
        assert get_unfinished_events() == [37]
        assert get_event(36).closed and get_event(36).playlist_id == "PLTC6BdLa8KfU"

    def test_old_and_recent_videos_are_recognised(self):
        assert get_past_uses(37, ["uRoT-bq0aYg", "tFY3tmW9qD4"]) == {
            "uRoT-bq0aYg": PastUse(36, recent=True), "tFY3tmW9qD4": PastUse(1, recent=False)}

    def test_the_spreadsheet_picks_are_in_their_order(self):
        picks = get_picks(37)

        assert {user_id: len(theirs) for user_id, theirs in picks.items()} == {HALLYU: 6, ALEXRANDIA: 11}
        assert [pick.video_id for pick in picks[HALLYU]] == [
            "IQ-ElDLNeDE", "HDfjcITn-pY", "t-71y2O1CTI", "I1agnHSpGmA", "_V2EnwdAwhw", "MftWYUjb5gA"]
        assert (picks[ALEXRANDIA][0].video_id, picks[ALEXRANDIA][-1].video_id) == ("zJ2xbfHEwNs", "mVdOwge-psE")
        assert all(pick.title for theirs in picks.values() for pick in theirs)

    def test_they_would_have_passed_the_forms_checks(self):
        assert not get_past_uses(37, [pick.video_id for theirs in get_picks(37).values() for pick in theirs])

    def test_running_it_again_changes_nothing(self, query, caplog):
        edited = get_picks(37)[ALEXRANDIA][:2]
        save_picks(37, ALEXRANDIA, edited)
        save_picks(37, HALLYU, [])

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            seed_potpourri_history()

        assert "added 0 rows" in caplog.text
        assert tuple(query(Database.POTPOURRI, COUNTS)[0]) == (37, 1548)
        assert get_picks(37) == {ALEXRANDIA: edited}


def test_the_log_says_what_was_added(databases, caplog):
    databases(Database.POTPOURRI)

    with caplog.at_level(logging.INFO, logger="iu-bot"):
        seed_potpourri_history()

    assert "added 1602 rows; it now has 36 past playlists with 1548 videos, and 17 picks for 37." in caplog.text


class TestProblems:
    """The bot starts whatever happens."""

    def test_a_failure_adds_nothing_and_is_logged(self, databases, query, monkeypatch, tmp_path, caplog):
        databases(Database.POTPOURRI)
        broken = tmp_path / "broken.sql"
        broken.write_text("BEGIN IMMEDIATE; INSERT INTO potpourri_events (number) VALUES (1); nonsense; COMMIT;")
        monkeypatch.setattr(potpourri_seed, "SEED_PATH", broken)

        seed_potpourri_history()

        assert "Couldn't add the K-Potpourri history" in caplog.text
        assert tuple(query(Database.POTPOURRI, COUNTS)[0]) == (0, 0)

    def test_nothing_happens_once_the_sql_is_deleted_or_without_a_database(self, databases, query, monkeypatch,
                                                                           tmp_path):
        seed_potpourri_history()
        databases(Database.POTPOURRI)
        monkeypatch.setattr(potpourri_seed, "SEED_PATH", tmp_path / "deleted.sql")

        seed_potpourri_history()

        assert tuple(query(Database.POTPOURRI, COUNTS)[0]) == (0, 0)


def test_it_runs_after_the_databases_are_created_and_before_the_bot_connects(monkeypatch):
    order = []
    monkeypatch.setattr(main_module.discord.utils, "setup_logging", lambda **_: None)
    monkeypatch.setattr(main_module.signal, "signal", lambda *_: None)
    monkeypatch.setattr(main_module, "initialize_databases", lambda: order.append("create"))
    monkeypatch.setattr(main_module, "seed_potpourri_history", lambda: order.append("seed"))

    def connect():
        order.append("connect")
        raise KeyboardInterrupt

    monkeypatch.setattr(main_module, "wait_for_network", connect)

    main_module.main()

    assert order == ["create", "seed", "connect"]
