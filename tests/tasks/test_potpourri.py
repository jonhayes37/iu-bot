"""Tests for tasks/potpourri.py: the missing picks buttons and the Wednesday reminder for a K-Potpourri event."""

import logging
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import discord
import pytest

from config import Channel, Database, Role
from db.potpourri import Pick, get_event, open_event, save_picks, set_picks_post, start_playlist
from tasks.potpourri import check_potpourri_reminders, reminder_window

# K-Potpourri 37: Sunday, January 17, 2027 at noon in Toronto. Its reminder is due on Wednesday the 13th at 3pm
START = datetime(2027, 1, 17, 17, 0, tzinfo=timezone.utc)
WEDNESDAY_3PM = "2027-01-13 20:00:00"


@pytest.fixture(autouse=True)
def _clock_and_database(frozen_time, databases):
    frozen_time(WEDNESDAY_3PM)
    databases(Database.BOT, Database.POTPOURRI)


@pytest.fixture(name="server")
def _server(make_guild, make_client, make_scheduled_event):
    """A server with #watch-parties, the Watch Parties role and K-Potpourri 37 scheduled."""
    guild = make_guild(channels=(Channel.COMMUNITY_EVENTS, Channel.WATCH_PARTIES), roles=(Role.WATCH_PARTIES,))
    event = make_scheduled_event("K-Potpourri 37", START)
    guild.scheduled_events = [event]
    return mock.Mock(guild=guild, event=event, channel=guild.text_channels[1], role=guild.roles[0],
                     client=make_client(guild=guild))


async def _tick(server):
    await check_potpourri_reminders.coro(server.client, server.guild.id)


@pytest.mark.parametrize("event_date, opens, closes", [
    (date(2027, 1, 17), "2027-01-13 20:00", "2027-01-16 05:00"),      # winter time
    (date(2027, 7, 18), "2027-07-14 19:00", "2027-07-17 04:00"),      # summer time
    (date(2027, 3, 14), "2027-03-10 20:00", "2027-03-13 05:00"),      # the clocks go forward that Sunday
    (date(2027, 11, 7), "2027-11-03 19:00", "2027-11-06 04:00"),      # the clocks go back that Sunday
    (date(2027, 1, 3), "2026-12-30 20:00", "2027-01-02 05:00"),       # across the new year
    (date(2027, 1, 16), "2027-01-13 20:00", "2027-01-16 05:00"),      # a Saturday has the same Wednesday and Friday
])
def test_the_window_runs_from_wednesday_3pm_to_the_end_of_friday_in_toronto(event_date, opens, closes):
    window = [moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M") for moment in reminder_window(event_date)]

    assert window == [opens, closes]


class TestTheReminder:
    """What is posted, where and when."""

    async def test_the_role_is_reminded_in_watch_parties(self, server):
        await _tick(server)

        event = get_event(37)
        assert [sent.content for sent in server.channel.sent] == [
            f"{server.role.mention} reminder if you’re coming to K-Potpourri this Sunday to [submit your picks]"
            f"(https://discord.com/channels/{server.guild.id}/{event.channel_id}/{event.message_id}) "
            "by end of day Friday!"]

    async def test_an_event_without_a_number_is_reminded_without_a_link(self, server):
        server.event.name = "K-Potpourri: Winter Special"

        await _tick(server)

        assert "this Sunday to submit your picks by end of day Friday!" in server.channel.sent[0].content

    async def test_there_is_no_reminder_once_the_playlist_is_made(self, server):
        open_event(37)
        save_picks(37, 1, [Pick("aaaaaaaaaa1")])
        start_playlist(37, [(1, Pick("aaaaaaaaaa1"))])

        await _tick(server)

        assert not server.channel.sent

    @pytest.mark.parametrize("now, posted", [
        ("2027-01-06 20:00:00", False),       # the Wednesday of the week before
        ("2027-01-13 19:59:59", False),
        ("2027-01-13 20:00:00", True),
        ("2027-01-14 23:00:00", True),        # created late, or the bot was down on Wednesday
        ("2027-01-16 04:59:59", True),        # the last second of Friday in Toronto
        ("2027-01-16 05:00:00", False),
    ])
    async def test_it_is_only_posted_between_wednesday_afternoon_and_the_end_of_friday(self, server, frozen_time,
                                                                                       now, posted):
        frozen_time(now)

        await _tick(server)

        assert len(server.channel.sent) == (1 if posted else 0)

    @pytest.mark.parametrize("name, posted", [
        ("K-Potpourri 37", True), ("k-potpourri 104: Winter Special", True), ("🎶 K-POTPOURRI 38", True),
        ("Movie night", False), ("Potpourri", False)])
    async def test_only_k_potpourri_events_get_one(self, server, name, posted):
        server.event.name = name

        await _tick(server)

        assert len(server.channel.sent) == (1 if posted else 0)

    async def test_a_cancelled_event_gets_none(self, server):
        server.event.status = discord.EventStatus.cancelled

        await _tick(server)

        assert not server.channel.sent


class TestOncePerDate:
    """Each K-Potpourri date is reminded once."""

    async def test_later_checks_do_not_repeat_it(self, server, query):
        await _tick(server)
        await _tick(server)

        assert len(server.channel.sent) == 1
        assert [row["event_date"] for row in query(Database.BOT, "SELECT event_date FROM potpourri_reminders")] == [
            "2027-01-17"]

    async def test_a_new_start_time_or_a_recreated_event_does_not_repeat_it(self, server, make_scheduled_event):
        await _tick(server)
        server.guild.scheduled_events = [make_scheduled_event("K-Potpourri 37", START + timedelta(hours=1))]

        await _tick(server)

        assert len(server.channel.sent) == 1

    async def test_an_event_moved_to_another_sunday_is_reminded_again(self, server, frozen_time):
        await _tick(server)
        server.event.start_time = START + timedelta(days=7)
        await _tick(server)
        assert len(server.channel.sent) == 1

        frozen_time("2027-01-20 20:00:00")
        await _tick(server)

        assert len(server.channel.sent) == 2

    async def test_the_start_of_event_thread_is_still_due(self, server, query):
        await _tick(server)

        assert not query(Database.BOT, "SELECT * FROM notified_events")


class TestFailures:
    """Problems are logged, and the reminder is tried again on the next check."""

    async def test_an_unknown_guild_is_reported(self, make_client, caplog):
        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await check_potpourri_reminders.coro(make_client(), 999)

        assert "Could not find guild with ID: 999" in caplog.text

    @pytest.mark.parametrize("channels, roles, missing", [
        ((), (Role.WATCH_PARTIES,), "#watch-parties"),
        ((Channel.WATCH_PARTIES,), (), "the Watch Parties role")])
    async def test_a_missing_channel_or_role_is_reported_and_not_recorded(
            self, server, make_guild, make_client, query, caplog, channels, roles, missing):
        guild = make_guild(channels=channels, roles=roles)
        guild.scheduled_events = [server.event]

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await check_potpourri_reminders.coro(make_client(guild=guild), guild.id)

        assert f"could not find {missing}." in caplog.text
        assert not query(Database.BOT, "SELECT * FROM potpourri_reminders")

    async def test_a_failed_post_is_logged_and_tried_again(self, server, caplog):
        send = server.channel.send.side_effect
        server.channel.send.side_effect = discord.Forbidden(mock.Mock(status=403, reason="x"), "no")

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await _tick(server)

        assert "Failed to post the picks reminder for 'K-Potpourri 37'" in caplog.text
        server.channel.send.side_effect = send
        await _tick(server)
        assert len(server.channel.sent) == 1


class TestMissingPicksButtons:
    """A K-Potpourri event whose picks button was never posted gets it on the next check."""

    @pytest.fixture(name="events_channel")
    def _events_channel(self, server, frozen_time):
        frozen_time("2027-01-02 12:00:00")          # well before the reminder
        return server.guild.text_channels[0]

    async def test_it_is_posted_once(self, server, events_channel):
        await _tick(server)
        await _tick(server)

        [post] = events_channel.sent
        assert "**K-Potpourri 37**" in post.content
        assert not server.channel.sent

    async def test_one_that_was_announced_already_is_left_alone(self, server, events_channel):
        open_event(37)
        set_picks_post(37, events_channel.id, 555)

        await _tick(server)

        assert not events_channel.sent

    async def test_a_brand_new_event_is_left_to_its_announcement(self, server, events_channel):
        server.event.id = discord.utils.time_snowflake(discord.utils.utcnow() - timedelta(minutes=1))

        await _tick(server)

        assert not events_channel.sent

    async def test_a_failure_is_logged_and_does_not_stop_the_reminder(self, server, events_channel, frozen_time,
                                                                      caplog):
        frozen_time(WEDNESDAY_3PM)
        events_channel.send.side_effect = discord.Forbidden(mock.Mock(status=403, reason="x"), "no")

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await _tick(server)

        assert "Failed to post the picks button for 'K-Potpourri 37'" in caplog.text
        assert len(server.channel.sent) == 1
