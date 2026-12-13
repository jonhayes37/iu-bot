"""Tests for tasks/scheduled_events.py: the thread opened 15 minutes before a community event."""

import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from unittest import mock

import discord
import pytest

from config import Channel, Database
from db.bot import mark_event_notified_db
from tasks import scheduled_events
from tasks.scheduled_events import check_upcoming_events

NOW = datetime(2026, 3, 17, 18, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _fixed_clock_and_database(frozen_time, databases, monkeypatch):
    frozen_time("2026-03-17 18:00:00")
    databases(Database.BOT)
    monkeypatch.setattr(scheduled_events, "_logged_skips", set())


@pytest.fixture(name="notified")
def _notified(query):
    """The IDs of the events whose reminder thread has been recorded as posted."""
    return lambda: [row["event_id"] for row in query(Database.BOT, "SELECT event_id FROM notified_events")]


@pytest.fixture(name="server")
def _server(make_guild, make_client, make_member):
    """The server with a #community-events channel, its thread factory, and the bot's client."""
    guild = make_guild(channels=(Channel.COMMUNITY_EVENTS,))
    thread = mock.MagicMock(spec=discord.Thread)
    thread.send = mock.AsyncMock()
    guild.text_channels[0].create_thread = mock.AsyncMock(return_value=thread)
    client = make_client(guild=guild)
    return mock.Mock(guild=guild, channel=guild.text_channels[0], thread=thread, client=client,
                     fan=make_member(user_id=1, name="Fan"), other_fan=make_member(user_id=2, name="Other"))


async def _tick(server):
    await check_upcoming_events.coro(server.client, server.guild.id)


class TestSetup:
    """The task needs the server and its channel."""

    async def test_runs_every_minute(self):
        assert check_upcoming_events.minutes == 1

    @pytest.mark.parametrize("guild_id", [None, 0])
    async def test_no_guild_id_is_reported(self, make_client, caplog, guild_id):
        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await check_upcoming_events.coro(make_client(), guild_id)

        assert "guild_id is not set" in caplog.text

    async def test_an_unknown_guild_is_reported(self, make_client, caplog):
        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await check_upcoming_events.coro(make_client(), 999)

        assert "Could not find guild with ID: 999" in caplog.text

    async def test_a_server_without_the_events_channel_is_reported(self, make_guild, make_client, caplog):
        guild = make_guild(channels=("general",))
        guild.scheduled_events = [mock.Mock()]

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await check_upcoming_events.coro(make_client(guild=guild), guild.id)

        assert "Could not find #community-events channel" in caplog.text


class TestWhichEventsAreNotified:
    """Only a scheduled event that starts within 15 minutes, once."""

    async def test_an_event_starting_soon_gets_a_thread(self, server, make_scheduled_event):
        server.guild.scheduled_events = [make_scheduled_event("Watch Party", NOW + timedelta(minutes=10),
                                                              attendees=(server.fan,))]

        await _tick(server)

        server.channel.create_thread.assert_awaited_once()

    @pytest.mark.parametrize("minutes, notified", [(16, False), (15, True), (14, True), (1, True), (-5, True)])
    async def test_the_fifteen_minute_boundary(self, server, make_scheduled_event, minutes, notified):
        # An event whose start time has passed but that is still 'scheduled' is included
        server.guild.scheduled_events = [make_scheduled_event("Watch Party", NOW + timedelta(minutes=minutes),
                                                              attendees=(server.fan,))]

        await _tick(server)

        assert server.channel.create_thread.await_count == (1 if notified else 0)

    @pytest.mark.parametrize("status", [discord.EventStatus.active, discord.EventStatus.completed,
                                        discord.EventStatus.cancelled])
    async def test_events_that_are_not_waiting_to_start_are_skipped(self, server, make_scheduled_event, status):
        server.guild.scheduled_events = [make_scheduled_event("Watch Party", NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,), status=status)]

        await _tick(server)

        server.channel.create_thread.assert_not_awaited()

    async def test_an_event_is_only_announced_once(self, server, make_scheduled_event):
        server.guild.scheduled_events = [make_scheduled_event("Watch Party", NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,))]

        await _tick(server)
        await _tick(server)

        assert server.channel.create_thread.await_count == 1

    async def test_an_event_announced_before_a_restart_is_not_announced_again(self, server, make_scheduled_event):
        event = make_scheduled_event("Watch Party", NOW + timedelta(minutes=5), attendees=(server.fan,))
        mark_event_notified_db(event.id, event.start_time)   # the thread was posted before the bot restarted
        server.guild.scheduled_events = [event]

        await _tick(server)

        server.channel.create_thread.assert_not_awaited()

    async def test_the_announcement_is_recorded_in_the_database(self, server, make_scheduled_event, notified):
        event = make_scheduled_event("Watch Party", NOW + timedelta(minutes=5), attendees=(server.fan,))
        server.guild.scheduled_events = [event]

        await _tick(server)

        assert notified() == [event.id]

    async def test_the_next_date_of_a_repeating_event_gets_its_own_thread(self, server, make_scheduled_event,
                                                                          frozen_time):
        # A repeating event keeps its ID; once a date is over, Discord moves its start time to the next one
        event = make_scheduled_event("K-Pop Talk", NOW + timedelta(minutes=5), attendees=(server.fan,))
        server.guild.scheduled_events = [event]
        await _tick(server)

        frozen_time("2026-03-24 18:00:00")
        event.start_time = NOW + timedelta(days=7, minutes=5)
        await _tick(server)

        assert server.channel.create_thread.await_count == 2

    async def test_events_far_off_are_not_looked_up(self, server, make_scheduled_event, monkeypatch):
        looked_up = mock.Mock(return_value=False)
        monkeypatch.setattr(scheduled_events, "was_event_notified_db", looked_up)
        server.guild.scheduled_events = [make_scheduled_event("Later", NOW + timedelta(hours=3),
                                                              attendees=(server.fan,))]

        await _tick(server)

        looked_up.assert_not_called()

    async def test_several_events_are_each_handled(self, server, make_scheduled_event):
        server.guild.scheduled_events = [
            make_scheduled_event("First", NOW + timedelta(minutes=5), attendees=(server.fan,)),
            make_scheduled_event("Second", NOW + timedelta(minutes=8), attendees=(server.fan,)),
            make_scheduled_event("Much later", NOW + timedelta(hours=3), attendees=(server.fan,))]

        await _tick(server)

        assert [c.kwargs["name"] for c in server.channel.create_thread.await_args_list] == ["First", "Second"]


class TestTheThread:
    """What is posted for an event."""

    async def test_a_public_thread_that_archives_after_a_day(self, server, make_scheduled_event):
        server.guild.scheduled_events = [make_scheduled_event("Watch Party", NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,))]

        await _tick(server)

        server.channel.create_thread.assert_awaited_once_with(
            name="Watch Party", type=discord.ChannelType.public_thread, auto_archive_duration=1440)

    async def test_the_attendees_are_mentioned(self, server, make_scheduled_event):
        server.guild.scheduled_events = [make_scheduled_event(
            "Watch Party", NOW + timedelta(minutes=5), attendees=(server.fan, server.other_fan))]

        await _tick(server)

        content = server.thread.send.await_args.kwargs["content"]
        assert content == f"**Watch Party** is starting soon!\n\n{server.fan.mention} {server.other_fan.mention}"

    async def test_bots_are_not_mentioned(self, server, make_scheduled_event, make_member):
        robot = make_member(user_id=99, name="Robot", bot=True)
        server.guild.scheduled_events = [make_scheduled_event(
            "Watch Party", NOW + timedelta(minutes=5), attendees=(robot, server.fan))]

        await _tick(server)

        content = server.thread.send.await_args.kwargs["content"]
        assert server.fan.mention in content and robot.mention not in content

    async def test_an_event_nobody_is_going_to_gets_no_thread(self, server, make_scheduled_event, make_member):
        robot = make_member(user_id=99, name="Robot", bot=True)
        server.guild.scheduled_events = [
            make_scheduled_event("Empty", NOW + timedelta(minutes=5)),
            make_scheduled_event("Only a bot", NOW + timedelta(minutes=5), attendees=(robot,))]

        await _tick(server)

        server.channel.create_thread.assert_not_awaited()

    async def test_at_most_50_attendees_are_read(self, server, make_scheduled_event, make_member):
        crowd = tuple(make_member(user_id=1000 + i, name=f"Fan {i}") for i in range(60))
        server.guild.scheduled_events = [make_scheduled_event("Big Party", NOW + timedelta(minutes=5),
                                                              attendees=crowd)]

        await _tick(server)

        assert server.thread.send.await_args.kwargs["content"].count("<@") == 50

    async def test_long_event_names_are_shortened_to_discords_100_character_limit(self, server,
                                                                                  make_scheduled_event):
        server.guild.scheduled_events = [make_scheduled_event("N" * 150, NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,))]

        await _tick(server)

        name = server.channel.create_thread.await_args.kwargs["name"]
        assert name == "N" * 97 + "..." and len(name) == 100

    async def test_a_100_character_name_is_left_alone(self, server, make_scheduled_event):
        server.guild.scheduled_events = [make_scheduled_event("N" * 100, NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,))]

        await _tick(server)

        assert server.channel.create_thread.await_args.kwargs["name"] == "N" * 100

    async def test_the_events_gif_is_attached(self, server, make_scheduled_event):
        server.guild.scheduled_events = [make_scheduled_event("Watch Party", NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,))]

        await _tick(server)

        assert server.thread.send.await_args.kwargs["file"].filename == "iu_event_thread.gif"

    async def test_without_the_gif_the_thread_still_gets_its_message(self, server, make_scheduled_event, tmp_path,
                                                                      monkeypatch, caplog, notified):
        monkeypatch.setattr(scheduled_events, "MEDIA_DIR", tmp_path)
        server.guild.scheduled_events = [make_scheduled_event("Watch Party", NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,))]

        with caplog.at_level(logging.WARNING, logger="iu-bot"):
            await _tick(server)

        assert "file" not in server.thread.send.await_args.kwargs
        assert "Event GIF not found" in caplog.text
        assert len(notified()) == 1


class TestFailures:
    """A problem with one event must not stop the others or leave it unannounced forever."""

    async def test_missing_permissions_are_logged_and_the_event_is_retried_next_tick(
            self, server, make_scheduled_event, caplog, notified):
        server.guild.scheduled_events = [make_scheduled_event("Watch Party", NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,))]
        server.channel.create_thread.side_effect = discord.Forbidden(mock.Mock(status=403, reason="x"), "no")

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await _tick(server)

        assert "lacks permissions to create threads or mention users for 'Watch Party'" in caplog.text
        assert not notified()
        server.channel.create_thread.side_effect = None
        await _tick(server)
        assert len(notified()) == 1

    async def test_an_unexpected_error_is_logged_and_the_next_event_is_still_handled(
            self, server, make_scheduled_event, caplog, notified):
        server.guild.scheduled_events = [
            make_scheduled_event("Broken", NOW + timedelta(minutes=5), attendees=(server.fan,)),
            make_scheduled_event("Fine", NOW + timedelta(minutes=6), attendees=(server.fan,))]
        server.channel.create_thread.side_effect = [RuntimeError("boom"), server.thread]

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await _tick(server)

        assert "Failed to process event warning for 'Broken' (ID" in caplog.text
        assert "RuntimeError: boom" in caplog.text       # with the traceback
        assert server.channel.create_thread.await_count == 2
        assert len(notified()) == 1

    async def test_a_database_failure_for_one_event_is_logged_and_the_next_event_is_still_handled(
            self, server, make_scheduled_event, caplog, monkeypatch):
        monkeypatch.setattr(scheduled_events, "was_event_notified_db",
                            mock.Mock(side_effect=[sqlite3.OperationalError("locked"), False]))
        server.guild.scheduled_events = [
            make_scheduled_event("Broken", NOW + timedelta(minutes=5), attendees=(server.fan,)),
            make_scheduled_event("Fine", NOW + timedelta(minutes=6), attendees=(server.fan,))]

        with caplog.at_level(logging.ERROR, logger="iu-bot"):
            await _tick(server)

        assert "Failed to process event warning for 'Broken' (ID" in caplog.text and "locked" in caplog.text
        assert [c.kwargs["name"] for c in server.channel.create_thread.await_args_list] == ["Fine"]


class TestLogging:
    """Every reason a date gets no thread is logged, once, so a missing reminder can be explained."""

    async def test_a_posted_thread_is_logged_with_the_event_and_the_number_mentioned(
            self, server, make_scheduled_event, caplog):
        event = make_scheduled_event("Watch Party", NOW + timedelta(minutes=5),
                                     attendees=(server.fan, server.other_fan))
        server.guild.scheduled_events = [event]

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            await _tick(server)

        assert (f"Sent 15-minute warning for 'Watch Party' (ID {event.id}, starting 2026-03-17 18:05 UTC), "
                f"mentioning 2 members.") in caplog.text

    async def test_an_event_nobody_is_going_to_is_logged_once(self, server, make_scheduled_event, caplog):
        event = make_scheduled_event("Empty", NOW + timedelta(minutes=5))
        server.guild.scheduled_events = [event]

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            await _tick(server)
            await _tick(server)

        assert caplog.text.count("No reminder thread for 'Empty'") == 1
        assert "no members marked interested (0 users returned, the event's count is 0)" in caplog.text

    async def test_an_event_that_people_join_late_still_gets_its_thread(self, server, make_scheduled_event):
        server.guild.scheduled_events = [make_scheduled_event("Late", NOW + timedelta(minutes=5))]
        await _tick(server)

        server.guild.scheduled_events = [make_scheduled_event("Late", NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,))]
        await _tick(server)

        server.channel.create_thread.assert_awaited_once()

    async def test_the_next_date_of_an_empty_repeating_event_is_logged_again(
            self, server, make_scheduled_event, caplog, frozen_time):
        event = make_scheduled_event("Empty", NOW + timedelta(minutes=5))
        server.guild.scheduled_events = [event]

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            await _tick(server)
            frozen_time("2026-03-24 18:00:00")
            event.start_time = NOW + timedelta(days=7, minutes=5)
            await _tick(server)

        assert caplog.text.count("No reminder thread for 'Empty'") == 2

    @pytest.mark.parametrize("status", [discord.EventStatus.active, discord.EventStatus.cancelled])
    async def test_an_event_started_or_cancelled_before_its_reminder_is_logged_once(
            self, server, make_scheduled_event, caplog, status):
        server.guild.scheduled_events = [make_scheduled_event("Early", NOW + timedelta(minutes=5),
                                                              attendees=(server.fan,), status=status)]

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            await _tick(server)
            await _tick(server)

        assert caplog.text.count(f"its status is {status.name} before its start time") == 1

    async def test_an_event_that_is_under_way_is_not_logged(self, server, make_scheduled_event, caplog):
        server.guild.scheduled_events = [make_scheduled_event("Running", NOW - timedelta(minutes=5),
                                                              attendees=(server.fan,),
                                                              status=discord.EventStatus.active)]

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            await _tick(server)

        assert "No reminder thread" not in caplog.text

    async def test_an_event_reminded_before_it_was_started_early_is_not_logged(
            self, server, make_scheduled_event, caplog):
        event = make_scheduled_event("Early", NOW + timedelta(minutes=5), attendees=(server.fan,),
                                     status=discord.EventStatus.active)
        mark_event_notified_db(event.id, event.start_time)
        server.guild.scheduled_events = [event]

        with caplog.at_level(logging.INFO, logger="iu-bot"):
            await _tick(server)

        assert "No reminder thread" not in caplog.text
