"""Makes sure every K-Potpourri event has its picks button, and reminds the Watch Parties role to use it."""

import logging
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import discord
from discord.ext import tasks
from discord.utils import snowflake_time, utcnow

from config import Channel, Role
from db.bot import mark_potpourri_reminded_db, was_potpourri_reminded_db
from db.potpourri import get_event
from tasks.common import keep_running
from ui.potpourri import ensure_picks_post
from utils.potpourri import is_potpourri, potpourri_number

logger = logging.getLogger('iu-bot')

SERVER_TIME_ZONE = ZoneInfo("America/Toronto")

# Picks are due by the end of the last Friday before the event; the reminder goes out that Wednesday
FRIDAY = 4
REMINDER_LEAD = timedelta(days=2)
REMINDER_TIME = time(15, 0)

# A new event's picks button is posted under its announcement (triggers/scheduled_events.py), so give that time
ANNOUNCEMENT_TIME = timedelta(minutes=5)


def reminder_window(event_date: date) -> tuple[datetime, datetime]:
    """
    When the reminder for an event on this date may be posted: from Wednesday at 3pm until the picks are
    due at the end of Friday (Toronto time). It is normally posted as the window opens; the rest covers
    the bot being down then, or an event created late.
    """
    picks_due = event_date - timedelta(days=(event_date.weekday() - FRIDAY - 1) % 7 + 1)
    opens = datetime.combine(picks_due - REMINDER_LEAD, REMINDER_TIME, tzinfo=SERVER_TIME_ZONE)
    closes = datetime.combine(picks_due + timedelta(days=1), time.min, tzinfo=SERVER_TIME_ZONE)
    return opens, closes


@tasks.loop(minutes=10)
@keep_running
async def check_potpourri_reminders(client: discord.Client, guild_id: int):
    """
    Posts the picks button of any K-Potpourri event that is missing it (the bot was down when the event was
    created, or the event was renamed), then the reminder of every one that is due it.
    """
    logger.debug("Checking for K-Potpourri reminders...")
    guild = client.get_guild(guild_id)
    if not guild:
        logger.error("Could not find guild with ID: %s", guild_id)
        return

    now = utcnow()
    for event in guild.scheduled_events:
        if not is_potpourri(event.name) or event.status != discord.EventStatus.scheduled:
            continue
        try:
            number = potpourri_number(event.name)
            if number and now - snowflake_time(event.id) > ANNOUNCEMENT_TIME:
                await ensure_picks_post(guild, number)
        except Exception:
            logger.exception("Failed to post the picks button for '%s' (ID %s); trying again on the next tick.",
                             event.name, event.id)
        try:
            await _remind_if_due(guild, event, now)
        except Exception:
            logger.exception("Failed to post the picks reminder for '%s' (ID %s); trying again on the next tick.",
                             event.name, event.id)


async def _remind_if_due(guild: discord.Guild, event: discord.ScheduledEvent, now: datetime):
    """Posts the event's reminder if it is time to and its date hasn't had one."""
    event_date = event.start_time.astimezone(SERVER_TIME_ZONE).date()
    opens, closes = reminder_window(event_date)
    if not opens <= now < closes or was_potpourri_reminded_db(event_date):
        return

    number = potpourri_number(event.name)
    potpourri = get_event(number) if number else None
    if potpourri and potpourri.closed:
        return                                     # the playlist has already been made

    channel = discord.utils.get(guild.text_channels, name=Channel.WATCH_PARTIES)
    role = discord.utils.get(guild.roles, name=Role.WATCH_PARTIES)
    if not channel or not role:
        logger.error("Can't post the picks reminder for '%s': could not find %s.", event.name,
                     "the Watch Parties role" if channel else "#watch-parties")
        return

    picks = "submit your picks"
    if potpourri and potpourri.message_id:
        picks = (f"[{picks}](https://discord.com/channels/{guild.id}/{potpourri.channel_id}/"
                 f"{potpourri.message_id})")
    await channel.send(f"{role.mention} reminder if you’re coming to K-Potpourri this {event_date:%A} to {picks} "
                       "by end of day Friday!")
    # Recorded after posting: a crash in between means one repeat, never a missed reminder
    mark_potpourri_reminded_db(event_date)
    logger.info("Posted the picks reminder for '%s' on %s.", event.name, event_date)
