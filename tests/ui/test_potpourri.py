"""Tests for ui/potpourri.py: the picks post and form, and the admin's playlist view."""

import logging
import sqlite3
from unittest import mock

import discord
import pytest

from config import DEFAULT_ADMIN_USER_ID, POTPOURRI_ORDER, Channel, Database
from db.potpourri import (
    Pick, VideoStatus, get_event, get_picks, open_event, save_picks, set_picks_post, set_video_status, start_playlist
)
from services.youtube import YouTubeUnavailableError
from testsupport.ui import button_labels, choose, fill, match_custom_id
from ui.base import DATABASE_ERROR
from ui.potpourri import (
    PicksModal, PicksView, PlaylistView, SubmitPicksButton, ensure_picks_post, finish_playlist, preview_embed
)

A, B, C = "aaaaaaaaaa1", "bbbbbbbbbb1", "cccccccccc1"
FIRST, SECOND = POTPOURRI_ORDER[:2]
NEWCOMER = 42


def _links(*video_ids):
    return "\n".join(f"https://youtu.be/{video_id}" for video_id in video_ids)


@pytest.fixture(name="youtube", autouse=True)
def _youtube(monkeypatch, databases):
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


@pytest.fixture(name="guild")
def _guild(make_guild, make_member):
    guild = make_guild(channels=(Channel.COMMUNITY_EVENTS,))
    guild.members = [make_member(FIRST, "HallyU"), make_member(NEWCOMER, "Newbie")]
    return guild


class TestPicksButton:
    """Pressing the button opens the form."""

    async def test_the_number_is_in_the_buttons_id(self, interaction):
        rebuilt = await SubmitPicksButton.from_custom_id(
            interaction, mock.Mock(), match_custom_id(SubmitPicksButton, "potpourri_picks:37"))

        assert rebuilt.number == 37
        assert rebuilt.item.style is discord.ButtonStyle.primary

    async def test_a_first_visit_opens_an_empty_form(self, interaction):
        await SubmitPicksButton(37).callback(interaction)

        modal = interaction.response.send_modal.await_args.args[0]
        assert (modal.title, modal.links.default) == ("K-Potpourri 37 picks", None)

    async def test_saved_picks_are_filled_in_to_edit(self, interaction):
        save_picks(37, interaction.user.id, [Pick(B), Pick(A)])

        await SubmitPicksButton(37).callback(interaction)

        assert interaction.response.send_modal.await_args.args[0].links.default == _links(B, A)

    @pytest.mark.parametrize("number", [36, 99])
    async def test_a_closed_or_unknown_one_refuses(self, interaction, number):
        open_event(36)
        start_playlist(36, [(1, Pick(A))])

        await SubmitPicksButton(number).callback(interaction)

        assert interaction.sent[0].content == f"🔒 Picks for K-Potpourri {number} are closed."
        assert interaction.sent[0].ephemeral

    async def test_the_form_fits_discords_limits(self):
        label = PicksModal(37, "").to_components()[0]

        assert len(label["label"]) <= 45 and len(label["description"]) <= 100
        assert label["description"] == ("One per line, up to 25, under 10 minutes each. "
                                        "They'll be added in the order you list them.")
        assert len(label["component"]["placeholder"]) <= 100


class TestSendingPicks:
    """What happens when the form is sent."""

    async def _send(self, interaction, text):
        modal = PicksModal(37, "")
        fill(modal.links, text)
        await modal.on_submit(interaction)
        return interaction.sent[-1]

    async def test_good_picks_are_saved_privately(self, interaction):
        reply = await self._send(interaction, _links(B, A))

        assert get_picks(37) == {interaction.user.id: [Pick(B, "Song b"), Pick(A, "Song a")]}
        assert reply.ephemeral
        assert "Your **2** picks are in for K-Potpourri 37" in reply.text
        assert "⚠️" not in reply.text

    async def test_an_old_repeat_is_saved_with_a_warning(self, interaction):
        for number, video_id in enumerate((A, *(f"other{i}abcde" for i in range(5))), start=30):
            open_event(number)
            start_playlist(number, [(1, Pick(video_id))])

        reply = await self._send(interaction, _links(A))

        assert "Your **1** pick is in" in reply.text
        assert "Played before" in reply.text and "• Song a (K-Potpourri 30)" in reply.text
        assert interaction.user.id in get_picks(37)

    async def test_an_unreachable_youtube_is_mentioned(self, interaction, youtube):
        youtube.snippets.side_effect = YouTubeUnavailableError("down")

        assert "couldn't reach YouTube to check" in (await self._send(interaction, _links(A))).text

    async def test_bad_picks_save_nothing_and_can_be_fixed(self, interaction, make_interaction):
        save_picks(37, interaction.user.id, [Pick(C)])
        typed = f"{_links(A)}\nnot a link"

        reply = await self._send(interaction, typed)

        assert get_picks(37) == {interaction.user.id: [Pick(C)]}
        assert "• **Line 2** isn't a YouTube video link: `not a link`" in reply.text
        assert reply.kwargs["file"].fp.read().decode() == typed
        view = reply.kwargs["view"]
        assert button_labels(view) == ["Fix my picks"]

        click = make_interaction(user=interaction.user)
        await view.fix.callback(click)
        assert click.response.send_modal.await_args.args[0].links.default == typed

    async def test_an_empty_form_withdraws_the_picks(self, interaction):
        save_picks(37, interaction.user.id, [Pick(A)])

        reply = await self._send(interaction, " \n ")

        assert "You have no picks for K-Potpourri 37 now" in reply.content
        assert not get_picks(37)

    @pytest.mark.parametrize("text", ["", _links(A)])
    async def test_picks_sent_after_closing_are_refused(self, interaction, text):
        start_playlist(37, [(1, Pick(B))])

        assert (await self._send(interaction, text)).content == "🔒 Picks for K-Potpourri 37 are closed."

    async def test_a_failed_save_hands_the_text_back(self, interaction):
        modal = PicksModal(37, "")
        fill(modal.links, _links(A))

        await modal.on_error(interaction, sqlite3.OperationalError("locked"))

        assert interaction.sent[0].content.startswith(DATABASE_ERROR)
        assert interaction.sent[0].kwargs["files"][0].fp.read().decode() == _links(A)


class TestTellingTheAdmin:
    """Each change to the picks is DMed to the admin with everyone's counts."""

    @pytest.fixture(name="send")
    def _send(self, guild, make_member, make_interaction):
        admin = make_member(DEFAULT_ADMIN_USER_ID, "Admin")

        async def send(text):
            interaction = make_interaction(user=guild.get_member(NEWCOMER), guild=guild)
            interaction.client.get_user.return_value = admin
            modal = PicksModal(37, "")
            fill(modal.links, text)
            await modal.on_submit(interaction)
            return [dm.content for dm in admin.sent]
        return send

    async def test_new_picks_come_with_everyones_counts_in_playlist_order(self, send):
        save_picks(37, FIRST, [Pick(C)])

        assert await send(_links(A, B)) == [
            "📥 **Newbie** sent picks for **K-Potpourri 37**!\nVideos so far: **3**\n• HallyU: 1\n• Newbie: 2"]

    async def test_changing_and_withdrawing_are_reported(self, send):
        await send(_links(A))
        await send(_links(A, B))

        assert (await send(""))[1:] == [
            "📥 **Newbie** changed their picks for **K-Potpourri 37**!\nVideos so far: **2**\n• Newbie: 2",
            "📥 **Newbie** withdrew their picks for **K-Potpourri 37**!\nVideos so far: **0**"]

    @pytest.mark.parametrize("text", ["", "not a link"])
    async def test_nothing_is_reported_when_nothing_changed(self, send, text):
        assert not await send(text)


class TestPicksPost:
    """The post with the button."""

    async def test_it_is_posted_once_and_remembered(self, guild):
        await ensure_picks_post(guild, 38)
        await ensure_picks_post(guild, 38)

        channel = guild.text_channels[0]
        assert len(channel.sent) == 1
        event = get_event(38)
        assert event.channel_id == channel.id and event.message_id

    async def test_a_finished_one_gets_no_post(self, guild):
        start_playlist(37, [(1, Pick(A))])

        await ensure_picks_post(guild, 37)

        assert not guild.text_channels[0].sent

    async def test_a_missing_channel_is_logged(self, make_guild, caplog):
        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await ensure_picks_post(make_guild(), 38)

        assert "could not find #community-events" in caplog.text
        assert get_event(38) is None

    async def test_a_closed_post_is_greyed_out(self):
        button = PicksView(37, closed=True).children[0].item

        assert (button.label, button.disabled) == ("Picks Closed", True)


class TestPreview:
    """Who has sent picks, shown before the playlist is made."""

    def test_members_are_in_playlist_order_with_new_ones_marked(self):
        text = preview_embed(37, {NEWCOMER: [Pick(C)], SECOND: [Pick(B)], FIRST: [Pick(A), Pick("d" * 11)]}).description

        assert "**4** videos from **3** members:" in text
        assert f"• <@{FIRST}>: 2\n• <@{SECOND}>: 1\n• <@{NEWCOMER}>: 1 🆕\n" in text
        assert "Not in the fixed order yet" in text

    def test_without_new_members_there_is_no_note(self):
        text = preview_embed(37, {FIRST: [Pick(A)]}).description

        assert "**1** video from **1** member:" in text and "🆕" not in text

    async def test_the_menu_names_members_even_if_they_left(self, guild):
        view = PlaylistView(37, "T", [NEWCOMER, SECOND, FIRST], guild)

        assert [option.label for option in view.menus[0].options] == ["HallyU", f"User {SECOND}", "Newbie"]

    async def test_more_members_than_a_menu_holds_get_a_second_one(self):
        view = PlaylistView(37, "T", range(1, 31), None)

        assert [len(menu.options) for menu in view.menus] == [25, 5]


class TestMakingThePlaylist:
    """Pressing Create playlist."""

    @pytest.fixture(name="press")
    def _press(self, guild, make_interaction):
        async def run(*skipped, title="K-Potpourri 37"):
            view = PlaylistView(37, title, get_picks(37), guild)
            choose(view.menus[0], *(str(user_id) for user_id in skipped))
            interaction = make_interaction(guild=guild, administrator=True)
            await view.menus[0].callback(interaction)
            await view.create.callback(interaction)
            return interaction.sent[-1]
        return run

    async def test_success_links_the_playlist_and_closes_the_post(self, press, guild, youtube):
        channel = guild.text_channels[0]
        message = mock.MagicMock(spec=discord.Message, edit=mock.AsyncMock())
        channel.fetch_message = mock.AsyncMock(return_value=message)
        set_picks_post(37, channel.id, 555)
        save_picks(37, SECOND, [Pick(B)])
        save_picks(37, FIRST, [Pick(A), Pick(C)])

        reply = await press(title="Summer")

        assert youtube.create.call_args.args[0] == "Summer"
        assert [call.args[1] for call in youtube.add.call_args_list] == [A, B, C]
        assert reply.embed.title == "K-Potpourri 37: playlist ready"
        assert reply.embed.description == ("Added **3/3** videos.\n"
                                           "🔗 https://www.youtube.com/playlist?list=PLnew")
        assert button_labels(message.edit.await_args.kwargs["view"]) == ["Picks Closed"]

    async def test_skipped_members_are_left_out(self, press, youtube):
        save_picks(37, FIRST, [Pick(A)])
        save_picks(37, SECOND, [Pick(B)])

        reply = await press(SECOND)

        assert [call.args[1] for call in youtube.add.call_args_list] == [A]
        assert f"Skipped: <@{SECOND}>" in reply.text

    async def test_new_members_are_given_as_lines_to_paste(self, press):
        save_picks(37, NEWCOMER, [Pick(A)])

        assert "```python\n42,  # Newbie\n```" in (await press()).text

    async def test_videos_played_since_are_named(self, press):
        save_picks(37, FIRST, [Pick(A, "Song A"), Pick(B)])
        open_event(36)
        start_playlist(36, [(1, Pick(A))])

        assert f"• Song A from <@{FIRST}> (K-Potpourri 36)" in (await press()).text

    async def test_only_the_first_ten_refused_videos_are_listed(self, press, youtube):
        youtube.add.return_value = False
        save_picks(37, FIRST, [Pick(f"vvvvvvvvv{i:02}") for i in range(13)])

        text = (await press()).text

        assert "Added **0/13** videos." in text
        assert text.count("\n• ") == 10 and "*...and 3 more.*" in text

    async def test_skipping_everyone_makes_nothing(self, press, youtube):
        save_picks(37, FIRST, [Pick(A)])

        assert (await press(FIRST)).content.startswith("❌ No playlist was made")
        assert not get_event(37).closed
        youtube.create.assert_not_called()

    async def test_a_post_that_cannot_be_edited_does_not_stop_the_playlist(self, press, guild, caplog):
        channel = guild.text_channels[0]
        channel.fetch_message.side_effect = discord.NotFound(mock.Mock(status=404, reason="x"), "gone")
        set_picks_post(37, channel.id, 555)
        save_picks(37, FIRST, [Pick(A)])

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            reply = await press()

        assert "Could not grey out the picks button" in caplog.text
        assert "**1/1**" in reply.text


class TestFinishing:
    """Carrying on with a playlist, and stopping early."""

    async def test_stopping_early_says_why_and_how_to_carry_on(self, interaction, youtube):
        youtube.create.return_value = None
        start_playlist(37, [(FIRST, Pick(A))])

        await finish_playlist(interaction, 37, "T")

        embed = interaction.sent[0].embed
        assert embed.title == "K-Potpourri 37: playlist not finished"
        assert "🔗" not in embed.description
        assert "Run `/create-potpourri-playlist` again" in embed.description

    async def test_it_is_not_filled_twice_at_once(self, interaction, monkeypatch, youtube):
        start_playlist(37, [(FIRST, Pick(A))])
        monkeypatch.setattr("ui.potpourri._filling", {37})

        await finish_playlist(interaction, 37, "T")

        assert "already being made" in interaction.sent[0].content
        youtube.create.assert_not_called()

    async def test_finished_videos_are_not_added_again(self, interaction, youtube):
        start_playlist(37, [(FIRST, Pick(A)), (FIRST, Pick(B))])
        set_video_status(37, 1, VideoStatus.ADDED)

        await finish_playlist(interaction, 37, "T")

        assert [call.args[1] for call in youtube.add.call_args_list] == [B]
        assert "**2/2**" in interaction.sent[0].text
