"""A task to enhance Discord scheduled events"""

import asyncio
import os
import logging
from datetime import datetime, timedelta
import discord
from discord.ext import tasks
from discord.utils import utcnow
from config import Channel, MEDIA_DIR
from db.bot import mark_event_notified_db, was_event_notified_db
from tasks.common import keep_running

logger = logging.getLogger('iu-bot')

REMINDER_LEAD = timedelta(minutes=15)

# The (event ID, start time, reason) of each skipped reminder already logged, so a skip is logged once
# rather than on every tick until the event starts. Kept in memory: after a restart it is logged once more.
_logged_skips: set[tuple[int, datetime, str]] = set()


def _describe(event: discord.ScheduledEvent) -> str:
    """The event's name, ID and start time, for the logs (a repeating event has one ID for every date)."""
    return f"'{event.name}' (ID {event.id}, starting {event.start_time:%Y-%m-%d %H:%M} UTC)"


def _log_skip_once(event: discord.ScheduledEvent, reason: str):
    """Logs why this date of the event gets no reminder, the first time it happens."""
    key = (event.id, event.start_time, reason)
    if key not in _logged_skips:
        _logged_skips.add(key)
        logger.info("No reminder thread for %s: %s.", _describe(event), reason)


@tasks.loop(minutes=1)
@keep_running
async def check_upcoming_events(client: discord.Client, guild_id: int):
    logger.debug("Running scheduled event check...")
    if not guild_id:
        logger.error("guild_id is not set.")
        return

    guild = client.get_guild(guild_id)
    if not guild:
        logger.error("Could not find guild with ID: %s", guild_id)
        return

    # Find your specific events channel
    channel = discord.utils.get(guild.text_channels, name=Channel.COMMUNITY_EVENTS)
    if not channel:
        logger.error("Could not find #community-events channel.")
        return

    now = utcnow()

    logger.debug("Checking for upcoming events in guild: %s", guild.name)
    for event in guild.scheduled_events:
        logger.debug("Handling event %s: status %s", _describe(event), event.status)
        if event.start_time - now > REMINDER_LEAD:
            continue

        try:
            await _remind(channel, event, now)
        except discord.Forbidden as ex:
            logger.error("Bot lacks permissions to create threads or mention users for %s: %s", _describe(event), ex)
        except Exception:
            logger.exception("Failed to process event warning for %s", _describe(event))


async def _remind(channel: discord.TextChannel, event: discord.ScheduledEvent, now: datetime):
    """Opens the reminder thread for an event starting within 15 minutes, unless this date already has one."""
    # Stored in the database rather than in memory, so a restart doesn't post the thread again
    if await asyncio.to_thread(was_event_notified_db, event.id, event.start_time):
        return

    if event.status != discord.EventStatus.scheduled:
        # Normal once the event has started; before its start time it means it was started early or cancelled
        if event.start_time > now:
            _log_skip_once(event, f"its status is {event.status.name} before its start time")
        return

    attendees = [user async for user in event.users(limit=50)]
    logger.debug("Found %d attendees for event: %s", len(attendees), event.name)
    members = [user for user in attendees if not user.bot]
    if not members:
        # Checked again every minute, in case someone marks themselves interested
        _log_skip_once(event, f"Discord returned no members marked interested "
                              f"({len(attendees)} users returned, the event's count is {event.user_count})")
        return

    # Create the thread. Discord limits thread names to 100 characters
    thread_name = event.name if len(event.name) <= 100 else event.name[:97] + "..."
    thread = await channel.create_thread(
        name=thread_name,
        type=discord.ChannelType.public_thread,
        auto_archive_duration=1440 # Archives after 24h
    )

    # Post the notification and the mentions
    mentions = " ".join(member.mention for member in members)
    msg = f"**{event.name}** is starting soon!\n\n{mentions}"
    gif_path = MEDIA_DIR / 'gifs' / 'iu_event_thread.gif'
    if os.path.exists(gif_path):
        await thread.send(content=msg, file=discord.File(gif_path))
    else:
        logger.warning("Event GIF not found at %s. Sending text-only warning.", gif_path)
        await thread.send(content=msg)

    # Recorded after posting: a crash in between means one repeat, never a missed reminder
    await asyncio.to_thread(mark_event_notified_db, event.id, event.start_time)
    logger.info("Sent 15-minute warning for %s, mentioning %d members.", _describe(event), len(members))
