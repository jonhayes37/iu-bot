"""Private notifications to the server admin."""

import logging

import discord

from config import admin_user_id

logger = logging.getLogger('iu-bot')


async def dm_admin(client: discord.Client, text: str):
    """DMs the admin. A DM that can't be sent is only logged, so it never breaks what it is about."""
    try:
        admin = client.get_user(admin_user_id()) or await client.fetch_user(admin_user_id())
        await admin.send(text)
    except discord.Forbidden:
        logger.warning("Could not DM admin (ID: %s). DMs might be closed.", admin_user_id())
    except discord.HTTPException as ex:
        logger.error("Failed to send admin notification DM: %s", ex)
