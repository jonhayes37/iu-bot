"""Tests for commands/potpourri.py: choosing the K-Potpourri whose playlist to make."""

from unittest import mock

import pytest

from commands.potpourri import create_potpourri_playlist
from config import Database
from db.potpourri import Pick, VideoStatus, open_event, save_picks, set_playlist_id, set_video_status, start_playlist
from ui.potpourri import PlaylistView

A = Pick("aaaaaaaaaa1", "Song A")


@pytest.fixture(name="add", autouse=True)
def _add(monkeypatch, databases):
    databases(Database.POTPOURRI)
    add = mock.Mock(return_value=True)
    monkeypatch.setattr("services.potpourri.add_video_to_playlist", add)
    return add


async def _run(admin_interaction, **options):
    await create_potpourri_playlist.callback(admin_interaction, **options)
    [reply] = admin_interaction.sent
    return reply


async def test_the_earliest_unfinished_one_is_previewed_privately(admin_interaction):
    for number in (38, 37):
        open_event(number)
        save_picks(number, 1, [A])

    reply = await _run(admin_interaction)

    assert reply.ephemeral and reply.embed.title == "K-Potpourri 37"
    view = reply.kwargs["view"]
    assert isinstance(view, PlaylistView) and (view.number, view.title) == (37, "K-Potpourri 37")


async def test_another_one_and_a_title_can_be_given(admin_interaction):
    open_event(37)
    open_event(38)
    save_picks(38, 1, [A])

    view = (await _run(admin_interaction, number=38, playlist_title="Winter")).kwargs["view"]

    assert (view.number, view.title) == (38, "Winter")


async def test_with_nothing_open(admin_interaction):
    assert (await _run(admin_interaction)).content == "❌ No K-Potpourri is taking picks right now."


async def test_an_unknown_number(admin_interaction):
    assert (await _run(admin_interaction, number=99)).content == "❌ I don't know a K-Potpourri 99."


async def test_without_any_picks(admin_interaction):
    open_event(37)

    assert "Nobody has sent picks for K-Potpourri 37 yet" in (await _run(admin_interaction)).content


class TestClosedOnes:
    """A playlist that was already started."""

    @pytest.fixture(autouse=True)
    def _started(self):
        open_event(37)
        start_playlist(37, [(1, A)])
        set_playlist_id(37, "PLold")

    async def test_one_that_stopped_partway_is_carried_on(self, admin_interaction, add):
        reply = await _run(admin_interaction)

        admin_interaction.response.defer.assert_awaited_once_with(ephemeral=True)
        add.assert_called_once_with("PLold", A.video_id)
        assert "playlist ready" in reply.embed.title

    async def test_a_finished_one_is_linked(self, admin_interaction, add):
        set_video_status(37, 1, VideoStatus.ADDED)

        reply = await _run(admin_interaction, number=37)

        assert reply.content.endswith("already made: https://www.youtube.com/playlist?list=PLold")
        add.assert_not_called()
