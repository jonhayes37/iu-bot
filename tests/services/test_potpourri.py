"""Tests for services/potpourri.py: checking a member's picks, and filling the playlist."""

from unittest import mock

import pytest

from config import POTPOURRI_ORDER, Database
from db.potpourri import (
    PastUse, Pick, VideoStatus, get_event, get_picks, get_playlist_videos, open_event, save_picks, start_playlist
)
from services.potpourri import MAX_PICKS, check_picks, close_picks, fill_playlist, shown_title
from services.youtube import QuotaExceededError, YouTubeUnavailableError

A, B, C = "aaaaaaaaaa1", "bbbbbbbbbb1", "cccccccccc1"
ME, FRIEND = POTPOURRI_ORDER[:2]


def _links(*video_ids):
    return "\n".join(f"https://youtu.be/{video_id}" for video_id in video_ids)


@pytest.fixture(name="youtube", autouse=True)
def _youtube(monkeypatch, databases):
    """The YouTube calls; every video exists and is accepted unless a test says otherwise."""
    databases(Database.POTPOURRI)
    open_event(37)
    calls = mock.Mock()
    calls.snippets.side_effect = lambda ids: {video_id: {"title": f"Song {video_id[0]}"} for video_id in ids}
    calls.create.return_value = "PLnew"
    calls.add.return_value = True
    monkeypatch.setattr("services.potpourri.get_video_snippets", calls.snippets)
    monkeypatch.setattr("services.potpourri.create_playlist", calls.create)
    monkeypatch.setattr("services.potpourri.add_video_to_playlist", calls.add)
    return calls


def _played(number, *video_ids):
    open_event(number)
    start_playlist(number, [(FRIEND, Pick(video_id)) for video_id in video_ids])


class TestCheckPicks:
    """Every line must be one YouTube video that can be played."""

    async def test_good_links_become_picks_in_order_with_their_titles(self):
        checked = await check_picks(37, ME, f"  https://www.youtube.com/watch?v={B}&list=PLx \n\n1. youtu.be/{A}?t=3")

        assert checked.picks == [Pick(B, "Song b"), Pick(A, "Song a")]
        assert (checked.problems, checked.repeats, checked.looked_up) == ([], [], True)

    @pytest.mark.parametrize("line, problem", [
        ("Good Day", "**Line 2** isn't a YouTube video link: `Good Day`"),
        ("https://example.com/`x`", "**Line 2** isn't a YouTube video link: `https://example.com/x`"),
        ("https://www.youtube.com/playlist?list=PLxxxxxxxxxxxxxxxx",
         "**Line 2** isn't a YouTube video link: `https://www.youtube.com/playlist?list=PLxxxxxxxxx…`"),
        (f"https://youtu.be/{B}z", f"**Line 2** isn't a YouTube video link: `https://youtu.be/{B}z`"),
        (f"https://youtu.be/{B} https://youtu.be/{C}",
         "**Line 2** has more than one link. Put each on its own line"),
        (f"https://youtu.be/{A}?t=5", "**Line 2** is the same video as line 1"),
    ])
    async def test_a_bad_line_is_named(self, line, problem):
        checked = await check_picks(37, ME, f"{_links(A)}\n{line}")

        assert checked.problems == [problem]

    async def test_too_many_lines(self, youtube):
        checked = await check_picks(37, ME, "x\n" * (MAX_PICKS + 1))

        assert checked.problems == ["You can send up to 25 videos, but you have 26 lines."]
        youtube.snippets.assert_not_called()

    async def test_nothing_is_looked_up_without_a_single_link(self, youtube):
        assert len((await check_picks(37, ME, "one\ntwo")).problems) == 2
        youtube.snippets.assert_not_called()

    async def test_a_private_or_deleted_video(self, youtube):
        youtube.snippets.side_effect = None
        youtube.snippets.return_value = {}

        checked = await check_picks(37, ME, _links(A))

        assert checked.problems == [f"**Line 1** is a private or deleted video: <https://youtu.be/{A}>"]

    async def test_a_video_someone_else_picked_is_refused_without_saying_who(self):
        save_picks(37, FRIEND, [Pick(A)])

        checked = await check_picks(37, ME, _links(A))

        assert checked.problems == ["**Line 1** has already been picked by someone else this time: Song a"]

    async def test_your_own_saved_picks_can_be_sent_again(self):
        save_picks(37, ME, [Pick(A)])

        assert not (await check_picks(37, ME, _links(B, A))).problems

    async def test_a_recent_video_is_refused_and_an_older_one_only_mentioned(self):
        _played(30, A)
        for number in range(32, 37):
            _played(number, B if number == 34 else f"other{number}abcd")

        checked = await check_picks(37, ME, _links(A, B, C))

        assert checked.problems == ["**Line 2** was in K-Potpourri 34, which is too recent to repeat: Song b"]
        assert checked.repeats == ["Song a (K-Potpourri 30)"]

    @pytest.mark.parametrize("error", [QuotaExceededError(RuntimeError("limit")), YouTubeUnavailableError("down")])
    async def test_picks_are_taken_unchecked_when_youtube_cannot_be_asked(self, youtube, error):
        youtube.snippets.side_effect = error

        checked = await check_picks(37, ME, _links(A))

        assert (checked.picks, checked.problems, checked.looked_up) == ([Pick(A)], [], False)


def test_titles_are_shortened_and_cannot_add_formatting():
    assert shown_title(Pick(A, "*" + "x" * 60)) == "\\*" + "x" * 48 + "…"


class TestClosePicks:
    """Saving the playlist's order from everyone's picks."""

    def test_everyone_takes_turns_without_the_skipped_members(self):
        save_picks(37, FRIEND, [Pick(C)])
        save_picks(37, ME, [Pick(A), Pick(B)])
        save_picks(37, 5, [Pick("dddddddddd1")])

        assert close_picks(37, {5}) == []
        assert [(video.user_id, video.video_id) for video in get_playlist_videos(37)] == [
            (ME, A), (FRIEND, C), (ME, B)]

    async def test_a_skipped_members_picks_are_not_used_up(self):
        save_picks(37, ME, [Pick(A)])
        save_picks(37, FRIEND, [Pick(B)])
        close_picks(37, {FRIEND})
        open_event(38)

        checked = await check_picks(38, FRIEND, _links(A, B))

        assert checked.problems == ["**Line 1** was in K-Potpourri 37, which is too recent to repeat: Song a"]
        assert get_picks(37)[FRIEND] == [Pick(B)]

    def test_a_video_played_since_it_was_picked_is_left_out(self):
        open_event(38)
        save_picks(38, ME, [Pick(A), Pick(B)])
        _played(37, A)

        assert close_picks(38, set()) == [(ME, Pick(A), PastUse(37, recent=True))]
        assert [video.video_id for video in get_playlist_videos(38)] == [B]

    def test_with_nothing_left_the_picks_stay_open(self):
        save_picks(37, ME, [Pick(A)])

        assert close_picks(37, {ME}) is None
        assert not get_event(37).closed

    def test_it_only_happens_once(self):
        save_picks(37, ME, [Pick(A)])

        assert close_picks(37, set()) == []
        assert close_picks(37, set()) is None


class TestFillPlaylist:
    """Sending the saved videos to YouTube."""

    @pytest.fixture(autouse=True)
    def _started(self):
        start_playlist(37, [(ME, Pick(A)), (FRIEND, Pick(B)), (ME, Pick(C))])

    def _statuses(self):
        return [str(video.status) for video in get_playlist_videos(37)]

    async def test_every_video_is_added_in_order(self, youtube):
        youtube.add.side_effect = [True, False, True]

        assert await fill_playlist(37, "Summer") is None

        youtube.create.assert_called_once_with("Summer", "K-Potpourri Playlist")
        assert youtube.add.call_args_list == [mock.call("PLnew", video_id) for video_id in (A, B, C)]
        assert self._statuses() == ["added", "failed", "added"]
        assert get_event(37).playlist_id == "PLnew"

    @pytest.mark.parametrize("error, reason", [
        (QuotaExceededError(RuntimeError("limit")), "used up today's YouTube allowance"),
        (YouTubeUnavailableError("down"), "can't reach YouTube")])
    async def test_it_carries_on_where_it_stopped(self, youtube, error, reason):
        youtube.add.side_effect = [True, error]
        assert reason in await fill_playlist(37, "T")
        assert self._statuses() == ["added", "pending", "pending"]

        youtube.add.side_effect = None
        assert await fill_playlist(37, "T") is None

        youtube.create.assert_called_once()
        assert [call.args[1] for call in youtube.add.call_args_list] == [A, B, B, C]
        assert self._statuses() == ["added"] * 3

    async def test_a_playlist_youtube_refuses_to_create(self, youtube):
        youtube.create.return_value = None

        assert "refused to create the playlist" in await fill_playlist(37, "T")
        assert self._statuses() == [str(VideoStatus.PENDING)] * 3
        youtube.add.assert_not_called()
