"""Tests for triggers/releases.py: YouTube links posted in #new-releases."""

import asyncio
import logging
import threading
from datetime import datetime, timezone
from unittest import mock

import discord
import pytest

from config import EMOJI_IU, Database
from db.releases import add_new_release, get_playlist_id_for_year, mark_release_processed, save_new_playlist
from services.youtube import QuotaExceededError, YouTubeUnavailableError
from triggers.releases import ReleaseResult, _process_release_url, store_new_release, store_new_releases

VIDEO_A, VIDEO_B = "aaaaaaaaaa1", "bbbbbbbbbb2"
POSTED = datetime(2026, 3, 17, 15, 0, tzinfo=timezone.utc)


def _url(video_id):
    return f"https://youtu.be/{video_id}"


def _snippet(published="2026-03-10T12:00:00Z"):
    return {"title": "A video", "publishedAt": published}


@pytest.fixture(autouse=True)
def _releases_database(databases):
    databases(Database.RELEASES)


@pytest.fixture(autouse=True)
def _fresh_release_lock(monkeypatch):
    """An asyncio.Lock belongs to the event loop that first waits on it, and each test has its own loop."""
    monkeypatch.setattr("triggers.releases.RELEASE_LOCK", asyncio.Lock())


@pytest.fixture(name="youtube", autouse=True)
def _youtube(monkeypatch):
    """The YouTube calls: every video exists (published this year), playlists can be made, adds succeed."""
    calls = mock.Mock()
    calls.snippets.side_effect = lambda ids: {video_id: _snippet() for video_id in ids}
    calls.create.return_value = "PL2026"
    calls.add.return_value = True
    monkeypatch.setattr("triggers.releases.get_video_snippets", calls.snippets)
    monkeypatch.setattr("triggers.releases.create_releases_playlist", calls.create)
    monkeypatch.setattr("triggers.releases.add_video_to_playlist", calls.add)
    return calls


@pytest.fixture(name="post")
def _post(make_message):
    def build(text, created_at=POSTED):
        message = make_message(text)
        message.created_at = created_at
        return message

    return build


def _rows(query):
    return [(r["video_id"], r["processed"]) for r in query(Database.RELEASES, "SELECT * FROM new_releases")]


class TestStoringALink:
    """A new link is stored, put on the year's playlist, and marked with a reaction."""

    async def test_a_new_release_is_stored_added_to_the_playlist_and_marked_processed(self, post, query, youtube):
        message = post(f"new mv {_url(VIDEO_A)}")

        await store_new_release(message)

        assert _rows(query) == [(VIDEO_A, 1)]
        youtube.add.assert_called_once_with("PL2026", VIDEO_A)
        message.add_reaction.assert_awaited_once_with(EMOJI_IU)

    async def test_the_years_playlist_is_created_once_and_remembered(self, post, youtube):
        await store_new_release(post(_url(VIDEO_A)))
        await store_new_release(post(_url(VIDEO_B)))

        youtube.create.assert_called_once_with(2026)
        assert get_playlist_id_for_year(2026) == "PL2026"
        assert [c.args[0] for c in youtube.add.call_args_list] == ["PL2026", "PL2026"]

    async def test_an_existing_playlist_is_reused(self, post, youtube):
        save_new_playlist(2026, "PLexisting")

        await store_new_release(post(_url(VIDEO_A)))

        youtube.create.assert_not_called()
        youtube.add.assert_called_once_with("PLexisting", VIDEO_A)

    async def test_the_message_time_is_what_is_stored(self, post, query):
        await store_new_release(post(_url(VIDEO_A)))

        assert query(Database.RELEASES, "SELECT timestamp FROM new_releases")[0]["timestamp"] == POSTED.isoformat()

    async def test_a_message_with_no_link_does_nothing(self, post, youtube):
        message = post("just chatting")

        await store_new_release(message)

        youtube.snippets.assert_not_called()
        message.add_reaction.assert_not_awaited()

    async def test_a_link_that_is_not_a_youtube_video_does_nothing(self, post, youtube):
        await store_new_release(post("https://example.com/watch?v=abc"))

        youtube.snippets.assert_not_called()

    async def test_several_links_in_one_message_are_all_stored_with_one_reaction(self, post, query):
        message = post(f"{_url(VIDEO_A)} and {_url(VIDEO_B)}")

        await store_new_release(message)

        assert sorted(_rows(query)) == [(VIDEO_A, 1), (VIDEO_B, 1)]
        message.add_reaction.assert_awaited_once()


class TestAnnouncingANewPlaylist:
    """The release that starts a new year's playlist also gets its link posted and pinned."""

    @pytest.fixture(name="pinnable")
    def _pinnable(self, post):
        """A message with a release, in a channel whose posts are the returned `sent` message."""
        message = post(_url(VIDEO_A))
        sent = mock.MagicMock(spec=discord.Message, pin=mock.AsyncMock())
        message.channel.send = mock.AsyncMock(return_value=sent)
        return message, sent

    async def test_the_link_is_posted_in_the_same_channel_and_pinned(self, pinnable):
        message, sent = pinnable

        await store_new_release(message)

        message.channel.send.assert_awaited_once_with(
            "**The 2026 releases playlist has been created!**\n"
            "New releases posted in this channel from December 1, 2025 to November 30, 2026 will be added to it: "
            "https://www.youtube.com/playlist?list=PL2026")
        sent.pin.assert_awaited_once_with(reason="2026 releases playlist")
        message.add_reaction.assert_awaited_once_with(EMOJI_IU)

    async def test_it_is_only_posted_when_the_playlist_is_created(self, post):
        first, second = post(_url(VIDEO_A)), post(_url(VIDEO_B))

        await store_new_releases([first, second])
        third = post(_url("ccccccccccc"))
        await store_new_release(third)

        assert [len(message.channel.sent) for message in (first, second, third)] == [1, 0, 0]

    async def test_no_playlist_no_post(self, post, youtube):
        youtube.create.return_value = None
        message = post(_url(VIDEO_A))

        await store_new_release(message)

        assert not message.channel.sent

    @pytest.mark.parametrize("failure", [{"return_value": False},
                                         {"side_effect": QuotaExceededError(ValueError("quotaExceeded"))}])
    async def test_it_is_posted_even_if_the_video_then_cannot_be_added(self, post, youtube, failure):
        youtube.add.configure_mock(**failure)
        message = post(_url(VIDEO_A))

        await store_new_release(message)

        assert "list=PL2026" in message.channel.sent[0].content
        message.add_reaction.assert_not_awaited()

    @pytest.mark.parametrize("step, logged", [
        ("send", "Could not post the 2026 releases playlist, so post and pin it by hand "
                 "(https://www.youtube.com/playlist?list=PL2026)"),
        ("pin", "Could not pin the 2026 releases playlist, so pin it by hand.")])
    async def test_a_failure_is_logged_and_the_release_is_still_marked(self, pinnable, caplog, step, logged):
        message, sent = pinnable
        refused = discord.Forbidden(mock.Mock(status=403, reason="x"), "Missing Permissions")
        (message.channel.send if step == "send" else sent.pin).side_effect = refused

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await store_new_release(message)

        assert logged in caplog.text
        message.add_reaction.assert_awaited_once_with(EMOJI_IU)


class TestDuplicatesAndRetries:
    """The same link twice, and links that didn't make it onto the playlist."""

    async def test_a_link_already_on_the_playlist_gets_no_second_reaction(self, post, youtube):
        first = post(_url(VIDEO_A))
        await store_new_release(first)
        second = post(_url(VIDEO_A))

        await store_new_release(second)

        second.add_reaction.assert_not_awaited()
        assert youtube.add.call_count == 1

    async def test_a_link_recorded_earlier_but_never_added_is_retried(self, post, query, youtube):
        add_new_release(VIDEO_A, _url(VIDEO_A), "old-message", POSTED)      # e.g. YouTube's quota ran out that day
        message = post(_url(VIDEO_A))

        await store_new_release(message)

        youtube.add.assert_called_once()
        assert _rows(query) == [(VIDEO_A, 1)]
        message.add_reaction.assert_awaited_once()

    async def test_a_playlist_that_cannot_be_created_leaves_the_link_pending_without_a_reaction(
            self, post, query, youtube):
        youtube.create.return_value = None
        message = post(_url(VIDEO_A))

        await store_new_release(message)

        assert _rows(query) == [(VIDEO_A, 0)]
        message.add_reaction.assert_not_awaited()
        assert get_playlist_id_for_year(2026) is None

    async def test_a_video_youtube_refuses_stays_pending_without_a_reaction(self, post, query, youtube):
        youtube.add.return_value = False
        message = post(_url(VIDEO_A))

        await store_new_release(message)

        assert _rows(query) == [(VIDEO_A, 0)]
        message.add_reaction.assert_not_awaited()


    @staticmethod
    async def _post_while_the_first_is_busy(first, second, slow_call):
        """Posts `first`, then `second` while `first` is stuck inside slow_call (a YouTube fake)."""
        started, release = threading.Event(), threading.Event()
        result = slow_call.return_value

        def slow(*_):
            started.set()
            release.wait(timeout=5)
            return result

        slow_call.side_effect = slow
        first_post = asyncio.create_task(store_new_release(first))
        await asyncio.to_thread(started.wait, 5)
        second_post = asyncio.create_task(store_new_release(second))
        await asyncio.sleep(0.05)              # give the second post the chance to race the first
        release.set()
        await asyncio.gather(first_post, second_post)

    async def test_the_same_video_posted_twice_at_once_is_added_only_once(self, post, query, youtube):
        """The second post waits for the first to finish, then sees a processed duplicate."""
        first, second = post(_url(VIDEO_A)), post(_url(VIDEO_A))

        await self._post_while_the_first_is_busy(first, second, youtube.add)

        youtube.add.assert_called_once_with("PL2026", VIDEO_A)
        assert _rows(query) == [(VIDEO_A, 1)]
        first.add_reaction.assert_awaited_once_with(EMOJI_IU)
        second.add_reaction.assert_not_awaited()

    async def test_two_posts_at_once_create_the_years_playlist_only_once(self, post, query, youtube):
        await self._post_while_the_first_is_busy(post(_url(VIDEO_A)), post(_url(VIDEO_B)), youtube.create)

        youtube.create.assert_called_once_with(2026)
        assert len(query(Database.RELEASES, "SELECT * FROM youtube_playlists")) == 1


class TestWhichVideosCount:
    """Only music from the current awards year is collected."""

    async def test_a_video_published_in_an_earlier_year_is_skipped(self, post, query, youtube, caplog):
        youtube.snippets.side_effect = lambda ids: {v: _snippet("2025-06-01T00:00:00Z") for v in ids}
        message = post(_url(VIDEO_A))

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            await store_new_release(message)

        assert _rows(query) == []
        message.add_reaction.assert_not_awaited()
        assert "Video year (2025) does not match active year (2026)" in caplog.text

    async def test_a_december_video_posted_in_december_counts_for_the_next_year(self, post, youtube, query):
        youtube.snippets.side_effect = lambda ids: {v: _snippet("2026-12-05T00:00:00Z") for v in ids}
        message = post(_url(VIDEO_A), created_at=datetime(2026, 12, 6, tzinfo=timezone.utc))

        await store_new_release(message)

        youtube.create.assert_called_once_with(2027)
        assert _rows(query) == [(VIDEO_A, 1)]

    async def test_a_november_video_shared_in_december_belongs_to_a_different_year_and_is_skipped(
            self, post, youtube, query):
        youtube.snippets.side_effect = lambda ids: {v: _snippet("2026-11-20T00:00:00Z") for v in ids}
        message = post(_url(VIDEO_A), created_at=datetime(2026, 12, 6, tzinfo=timezone.utc))

        await store_new_release(message)

        assert _rows(query) == []

    async def test_a_video_youtube_cannot_find_is_skipped_with_a_warning(self, post, youtube, query, caplog):
        youtube.snippets.side_effect = lambda ids: {}
        message = post(_url(VIDEO_A))

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            await store_new_release(message)

        assert "Could not fetch publish date for aaaaaaaaaa1" in caplog.text
        assert _rows(query) == []

    async def test_a_used_up_quota_stores_nothing_and_says_to_backfill_later(self, post, youtube, query, caplog):
        youtube.snippets.side_effect = QuotaExceededError(ValueError("quotaExceeded"))
        message = post(f"{_url(VIDEO_A)} {_url(VIDEO_B)}")

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            await store_new_release(message)

        assert _rows(query) == []
        assert "YouTube quota used up; skipping 2 release links" in caplog.text
        message.add_reaction.assert_not_awaited()

    async def test_when_youtube_cannot_be_reached_nothing_is_stored(self, post, youtube, query, caplog):
        youtube.snippets.side_effect = YouTubeUnavailableError("token.json missing")

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            await store_new_release(post(_url(VIDEO_A)))

        assert "YouTube can't be reached; skipping 1 release links." in caplog.text
        assert _rows(query) == []


    async def test_the_year_turns_over_at_midnight_toronto_time_like_the_awards(self, post, query, youtube):
        """22:30 on November 30 in Toronto is already December 1 in UTC, but it is still the 2026 awards."""
        youtube.snippets.side_effect = lambda ids: {i: _snippet("2026-12-01T03:00:00Z") for i in ids}
        posted = datetime(2026, 12, 1, 3, 30, tzinfo=timezone.utc)

        await store_new_release(post(_url(VIDEO_A), created_at=posted))

        assert _rows(query) == [(VIDEO_A, 1)]
        youtube.create.assert_called_once_with(2026)


class TestBatches:
    """A backfill hands over many messages at once."""

    async def test_all_the_videos_are_looked_up_in_one_request(self, post, youtube):
        messages = [post(_url(VIDEO_A)), post("no link"), post(f"{_url(VIDEO_B)} {_url(VIDEO_A)}")]

        await store_new_releases(messages)

        youtube.snippets.assert_called_once_with([VIDEO_A, VIDEO_B, VIDEO_A])

    async def test_only_messages_that_added_something_get_the_reaction(self, post):
        first, second, third = post(_url(VIDEO_A)), post(_url(VIDEO_A)), post("nothing")

        await store_new_releases([first, second, third])

        first.add_reaction.assert_awaited_once()
        second.add_reaction.assert_not_awaited()          # the same video was already added by the first
        third.add_reaction.assert_not_awaited()

    async def test_no_messages_do_nothing(self, youtube):
        await store_new_releases([])

        youtube.snippets.assert_not_called()


class TestProcessReleaseUrl:
    """The worker that runs in a thread."""

    def test_an_error_is_logged_and_reported_as_not_processed(self, monkeypatch, caplog):
        monkeypatch.setattr("triggers.releases.add_new_release", mock.Mock(side_effect=RuntimeError("disk full")))

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            result = _process_release_url(_url(VIDEO_A), VIDEO_A, "1", POSTED, 2026, POSTED)

        assert result == ReleaseResult(added=False, new_playlist_id=None)
        assert "Failed to process release aaaaaaaaaa1: disk full" in caplog.text

    def test_a_processed_link_is_not_processed_again(self):
        assert _process_release_url(_url(VIDEO_A), VIDEO_A, "1", POSTED, 2026, POSTED).added
        mark_release_processed(VIDEO_A)

        assert not _process_release_url(_url(VIDEO_A), VIDEO_A, "2", POSTED, 2026, POSTED).added
