"""Tests for db/potpourri.py: picks, playlists, and which videos count as already played."""

import sqlite3

import pytest

from config import Database
from db.potpourri import (
    PastUse, Pick, PlaylistVideo, PotpourriEvent, VideoStatus, get_event, get_past_uses, get_picks,
    get_playlist_videos, get_taken_videos, get_unfinished_events, open_event, save_picks, set_picks_post,
    set_playlist_id, set_video_status, start_playlist
)

A, B, C = Pick("aaaaaaaaaa1", "Song A"), Pick("bbbbbbbbbb1", "Song B"), Pick("cccccccccc1")


@pytest.fixture(autouse=True)
def _database(databases):
    databases(Database.POTPOURRI)
    open_event(37)


def _play(number, *picks, status=VideoStatus.ADDED):
    open_event(number)
    start_playlist(number, [(1, pick) for pick in picks])
    for position in range(1, len(picks) + 1):
        set_video_status(number, position, status)


class TestEvents:
    """Opening a K-Potpourri and what is known about it."""

    def test_a_new_one_is_open_with_nothing_posted(self):
        assert get_event(37) == PotpourriEvent(37, None, None, None, closed=False)
        assert get_event(38) is None

    def test_its_post_and_playlist_are_remembered_and_opening_it_again_keeps_them(self):
        set_picks_post(37, 10, 555)
        set_playlist_id(37, "PLx")
        open_event(37)

        assert get_event(37) == PotpourriEvent(37, 10, 555, "PLx", closed=False)

    def test_unfinished_ones_are_open_or_stopped_partway(self):
        _play(35, A)
        _play(36, B, status=VideoStatus.PENDING)
        open_event(38)

        assert get_unfinished_events() == [36, 37, 38]


class TestPicks:
    """Saving, editing and withdrawing picks."""

    def test_they_keep_the_order_they_were_given_in(self):
        assert save_picks(37, 1, [B, A]) and save_picks(37, 2, [C])

        assert get_picks(37) == {1: [B, A], 2: [C]}

    def test_saving_again_replaces_only_that_members_picks(self):
        save_picks(37, 1, [A, B])
        save_picks(37, 2, [C])
        save_picks(37, 1, [B])

        assert get_picks(37) == {1: [B], 2: [C]}

    def test_saving_none_withdraws_them(self):
        save_picks(37, 1, [A])

        assert save_picks(37, 1, []) is True
        assert not get_picks(37)

    def test_a_closed_or_unknown_one_takes_no_picks(self):
        save_picks(37, 1, [A])
        start_playlist(37, [(1, A)])

        assert save_picks(37, 1, [B]) is False
        assert save_picks(99, 1, [B]) is False
        assert get_picks(37) == {1: [A]}

    def test_a_video_another_member_has_is_refused_and_the_old_picks_kept(self):
        save_picks(37, 1, [A])
        save_picks(37, 2, [B])

        assert get_taken_videos(37, 2) == {A.video_id}
        with pytest.raises(sqlite3.IntegrityError):
            save_picks(37, 2, [A])
        assert get_picks(37)[2] == [B]


class TestPlaylist:
    """The saved playlist."""

    def test_it_is_saved_in_order_and_closes_the_picks(self):
        assert start_playlist(37, [(2, B), (1, A)]) is True
        set_video_status(37, 1, VideoStatus.FAILED)

        assert get_event(37).closed
        assert get_playlist_videos(37) == [PlaylistVideo(1, B.video_id, 2, "Song B", VideoStatus.FAILED),
                                           PlaylistVideo(2, A.video_id, 1, "Song A", VideoStatus.PENDING)]

    def test_it_can_only_be_started_once(self):
        start_playlist(37, [(1, A)])

        assert start_playlist(37, [(1, B)]) is False
        assert start_playlist(99, [(1, B)]) is False
        assert [video.video_id for video in get_playlist_videos(37)] == [A.video_id]


class TestPastUses:
    """Which videos have been played before, and whether that is too recent."""

    def test_the_latest_use_counts(self):
        _play(20, A, B)
        _play(36, A)

        assert get_past_uses(37, [A.video_id, B.video_id, C.video_id]) == {
            A.video_id: PastUse(36, recent=True), B.video_id: PastUse(20, recent=True)}

    def test_only_the_last_five_playlists_are_recent_whatever_their_numbers(self):
        _play(30, A)
        _play(31, B)
        for number in (32, 34, 35, 36):            # there was no 33
            _play(number, Pick(f"other{number}abcd"))

        assert get_past_uses(37, [A.video_id, B.video_id]) == {
            A.video_id: PastUse(30, recent=False), B.video_id: PastUse(31, recent=True)}

    def test_refused_videos_and_its_own_playlist_do_not_count(self):
        _play(36, A, status=VideoStatus.FAILED)
        _play(37, B)

        assert not get_past_uses(37, [A.video_id, B.video_id])

    def test_picks_that_were_never_played_do_not_count(self):
        save_picks(37, 1, [A])

        assert not get_past_uses(38, [A.video_id])

    def test_no_videos(self):
        assert not get_past_uses(37, [])
