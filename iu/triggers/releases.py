"""
Handles parsing messages for YouTube links and storing them in the database.
"""

import asyncio
import re
import logging
from dataclasses import dataclass
from datetime import datetime
import discord
from config import EMOJI_IU
from db.releases import AddResult, add_new_release, get_playlist_id_for_year, save_new_playlist, mark_release_processed
from services.youtube import (
    QuotaExceededError, YouTubeUnavailableError, add_video_to_playlist, create_releases_playlist, extract_video_id,
    get_video_snippets, parse_publish_date
)
from utils.end_of_year import award_year_for

logger = logging.getLogger('iu-bot')

# The YouTube work runs in worker threads, so two messages could otherwise be processed at once. One
# release is handled at a time so that a video posted twice in quick succession sees the first post's
# finished state (and is a duplicate) instead of being added to the playlist again, and so the year's
# playlist can't be created twice.
RELEASE_LOCK = asyncio.Lock()


@dataclass
class ReleaseResult:
    """What came of one link: whether its video was added, and the year's playlist if it had to be created."""
    added: bool = False
    new_playlist_id: str | None = None


async def store_new_release(message: discord.Message):
    """Parses a message, stores the release, and automatically syncs it to YouTube."""
    await store_new_releases([message])

async def store_new_releases(messages: list[discord.Message]):
    """
    Handles the YouTube links in several messages at once. Their videos are looked up together
    (up to 50 per YouTube request), which matters for a backfill over many messages.
    """
    links = []  # (message, url, video_id)
    for message in messages:
        for url in re.findall(r'(https?://[^\s]+)', message.content):
            video_id = extract_video_id(url)
            if video_id:
                links.append((message, url, video_id))

    if not links:
        return

    # The video lookup, playlist creation, and playlist insert are all blocking YouTube API /
    # sqlite calls. Running them in threads keeps a slow response from stalling the bot's event
    # loop for every other user while a link is being processed.
    try:
        snippets = await asyncio.to_thread(get_video_snippets, [video_id for _, _, video_id in links])
    except QuotaExceededError:
        logger.warning("YouTube quota used up; skipping %d release links. Run /backfill-new-releases for them "
                       "after it resets.", len(links))
        return
    except YouTubeUnavailableError:
        logger.warning("YouTube can't be reached; skipping %d release links. Run /backfill-new-releases for them "
                       "once it can.", len(links))
        return

    reacted_messages = {}
    new_playlists = []  # (channel, year, playlist ID)
    async with RELEASE_LOCK:
        for message, url, video_id in links:
            snippet = snippets.get(video_id)
            if not snippet:
                logger.warning("Could not fetch publish date for %s. Skipping.", video_id)
                continue

            award_year = award_year_for(message.created_at)
            result = await asyncio.to_thread(
                _process_release_url, url, video_id, str(message.id), message.created_at,
                award_year, parse_publish_date(snippet)
            )
            if result.added:
                reacted_messages[message.id] = message
            if result.new_playlist_id:
                new_playlists.append((message.channel, award_year, result.new_playlist_id))

    for channel, award_year, playlist_id in new_playlists:
        await _announce_playlist(channel, award_year, playlist_id)
    for message in reacted_messages.values():
        await message.add_reaction(EMOJI_IU)

async def _announce_playlist(channel: discord.TextChannel, award_year: int, playlist_id: str):
    """
    Posts and pins the link to a new year's playlist. This is only tried when the playlist is created, so a
    failure is logged with what to do by hand, and doesn't affect the release that was posted.
    """
    url = f"https://www.youtube.com/playlist?list={playlist_id}"
    try:
        post = await channel.send(
            f"**The {award_year} releases playlist has been created!**\n"
            f"New releases posted in this channel from December 1, {award_year - 1} to November 30, {award_year} "
            f"will be added to it: {url}")
    except discord.HTTPException as ex:
        logger.error("Could not post the %s releases playlist, so post and pin it by hand (%s): %s",
                     award_year, url, ex)
        return
    try:
        await post.pin(reason=f"{award_year} releases playlist")
    except discord.HTTPException as ex:
        logger.error("Could not pin the %s releases playlist, so pin it by hand. IU needs the Pin Messages "
                     "permission in the channel: %s", award_year, ex)

def _process_release_url(url: str, video_id: str, message_id: str, msg_time: datetime,
                         award_year: int, publish_date: datetime) -> ReleaseResult:
    """Synchronous worker: validates, stores, and syncs a single release URL to YouTube."""
    # Filled in as it goes, so a playlist that was created is reported even if adding the video then fails
    result = ReleaseResult()
    try:
        # If the video isn't from the current year, ignore it
        video_award_year = award_year_for(publish_date)
        if video_award_year != award_year:
            logger.info("Skipped %s: Video year (%s) does not match active year (%s).",
                        video_id, video_award_year, award_year)
            return result

        # Save to database initially as unprocessed (processed=0)
        added = add_new_release(video_id=video_id, original_url=url, message_id=message_id, msg_time=msg_time)
        if added is AddResult.DUPLICATE:
            return result

        # Check for existing playlist for this specific year
        playlist_id = get_playlist_id_for_year(award_year)

        # Create the playlist if it doesn't exist
        if not playlist_id:
            logger.info("Playlist for %s not found. Creating...", award_year)
            playlist_id = create_releases_playlist(award_year)
            if playlist_id:
                save_new_playlist(award_year, playlist_id)
                result.new_playlist_id = playlist_id

        # Add video and mark as processed
        if playlist_id:
            success = add_video_to_playlist(playlist_id, video_id)
            if success:
                mark_release_processed(video_id)
                result.added = True

    except Exception as ex:
        logger.error("Failed to process release %s: %s", video_id, ex)
    return result
