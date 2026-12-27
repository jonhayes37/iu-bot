"""Commands for list events: the admin's, and members looking back at their own picks."""

import io
import logging
import re
import discord
from db.lists import (
    create_new_event, close_event, get_all_submissions, get_event_details, get_user_lists, set_event_message_id
)
from ui.lists import SubmitListButton
from ui.results import MAX_EMBED_LENGTH
from utils.discord_files import text_file
from utils.validation import admin_only
from utils.waylt import edition, is_waylt

logger = logging.getLogger('iu-bot')

# The event ID is part of the button's ID, which Discord limits to 100 characters
EVENT_ID_PATTERN = re.compile(r'[A-Za-z0-9_-]{1,64}')
# The name heads the announcement (and the form, cut to Discord's 45 characters for a form title), and
# Discord refuses to open a form whose placeholder is over 100 characters, so every Submit click would fail
MAX_EVENT_NAME_LENGTH = 100
MAX_PLACEHOLDER_LENGTH = 100
DEFAULT_PLACEHOLDER = "1. Berry Good // Don't Believe\n2. IVE // All Night (https://youtu.be/xU8mQMLx0tk?t=27)\n..."

@discord.app_commands.command(name='create-list-event', description="[Admin] Start a new list submission event.")
@discord.app_commands.describe(
    event_id="A short unique code: letters, numbers, - and _ (e.g., mid_2026)",
    event_name="The event's title, shown on the announcement and the form",
    expected_count="How many items each list must have (0 for no fixed number)",
    placeholder="The example text shown in the empty submission form"
)
@admin_only
async def create_list_event(
    interaction: discord.Interaction,
    event_id: str,
    event_name: discord.app_commands.Range[str, 1, MAX_EVENT_NAME_LENGTH],
    expected_count: int = 0,
    placeholder: discord.app_commands.Range[str, 1, MAX_PLACEHOLDER_LENGTH] = DEFAULT_PLACEHOLDER
):
    """Creates the event in the DB and posts a clean button."""
    await interaction.response.defer(ephemeral=True)

    if not EVENT_ID_PATTERN.fullmatch(event_id):
        await interaction.followup.send(
            "The event ID can only use letters, numbers, `-` and `_` (up to 64 characters), for example `mid_2026`.")
        return

    if not create_new_event(event_id, event_name, expected_count, placeholder):
        await interaction.followup.send(f"An event with the ID `{event_id}` already exists.")
        return

    view = discord.ui.View(timeout=None)
    view.add_item(SubmitListButton(event_id))

    # Post it to the channel with a minimal anchor text
    msg_content = f"**{event_name}**\nClick below to submit your list!"
    if is_waylt(event_name):
        msg_content += "\nUse `/my-listening-to-picks` to see what you've picked in past videos."
    announcement_msg = await interaction.channel.send(content=msg_content, view=view)
    set_event_message_id(event_id, f"{interaction.channel.id}:{announcement_msg.id}")

    await interaction.delete_original_response()

@discord.app_commands.command(name='close-list-event',
                              description="[Admin] Close an active list event and disable its button.")
@discord.app_commands.describe(event_id="The code of the event to close (e.g., mid_2026)")
@admin_only
async def close_list_event(
    interaction: discord.Interaction,
    event_id: str
):
    await interaction.response.defer(ephemeral=True)

    # Look up the event to get the saved message_id
    event_details = get_event_details(event_id)
    if not event_details:
        await interaction.followup.send(f"Could not find event `{event_id}` in the database.", ephemeral=True)
        return

    stored_message_id = event_details.get("message_id")
    if not stored_message_id:
        await interaction.followup.send(f"Event `{event_id}` exists, but it has no message ID to update.",
                                        ephemeral=True)
        return

    # Update the Database
    success = close_event(event_id)
    if not success:
        await interaction.followup.send("Failed to close event in the database.", ephemeral=True)
        return

    # Stored as "channel_id:message_id", since this may be run from a different channel than the announcement's
    channel_id, message_id = stored_message_id.split(":", 1)
    try:
        channel = interaction.guild.get_channel(int(channel_id)) or \
            await interaction.guild.fetch_channel(int(channel_id))
    except (discord.NotFound, discord.Forbidden):
        channel = None

    if not channel:
        await interaction.followup.send(
            "Event closed in DB, but the channel the announcement was posted in no longer exists.",
            ephemeral=True
        )
        return

    # Find the announcement message and edit the button
    try:
        message = await channel.fetch_message(int(message_id))
        view = discord.ui.View(timeout=None)
        view.add_item(SubmitListButton(event_id, closed=True))

        await message.edit(view=view)
        await interaction.followup.send(f"Event `{event_id}` closed!", ephemeral=True)

    except discord.NotFound:
        await interaction.followup.send("Event closed in DB, but the original message was deleted from the channel.",
                                        ephemeral=True)
    except Exception as ex:
        logger.error("Error updating message for closed event %s: %s", event_id, ex)
        await interaction.followup.send("Event closed, but failed to edit the message.", ephemeral=True)

@discord.app_commands.command(name='export-lists',
              description="[Admin] Export all list submissions for a specific event to .txt files.")
@discord.app_commands.describe(event_id="The code of the event to export (e.g., mid_2026)")
@admin_only
async def export_lists(interaction: discord.Interaction, event_id: str):
    """Fetches data, formats it via the helper, and uploads the files to Discord."""
    await interaction.response.defer(ephemeral=True)

    event_details = get_event_details(event_id)
    if not event_details:
        await interaction.followup.send(f"Could not find event `{event_id}`.")
        return

    submissions = get_all_submissions(event_id)
    if not submissions:
        await interaction.followup.send(f"No submissions found for `{event_id}` yet!")
        return

    event_name = event_details.get('event_name', event_id)
    lists_string, url_string = _process_export_data(event_name, submissions)

    lists_file = discord.File(
        fp=io.BytesIO(lists_string.encode('utf-8')),
        filename=f"{event_id}_stats.txt"
    )
    urls_file = discord.File(
        fp=io.BytesIO(url_string.encode('utf-8')),
        filename=f"{event_id}_urls.txt"
    )

    await interaction.followup.send(
        content=f"Exported **{len(submissions)}** submissions for `{event_id}`!",
        files=[lists_file, urls_file]
    )

def _process_export_data(event_name: str, submissions: list[dict]) -> tuple[str, str]:
    """
    Transforms raw submission data into two TXT strings.
    Returns: (stats_string, editor_string)
    """
    stats_buffer = io.StringIO()
    editor_buffer = io.StringIO()

    editor_buffer.write(f"URL REFERENCE SHEET: {event_name}\n")
    editor_buffer.write("="*50 + "\n\n")

    for sub in submissions:
        username = sub.get('username', 'Unknown User')
        clean_text = sub.get('cleaned_text', '')
        urls_raw = sub.get('extracted_urls', '')

        # The same "--- name ---" header as the end of year export, so stats/ reads both the same way
        stats_buffer.write(f"--- {username} ---\n{clean_text}\n\n")
        if urls_raw:
            urls = urls_raw.split(',')
            lines = clean_text.split('\n')

            if any(u.strip() for u in urls):
                editor_buffer.write(f"--- {username} ---\n")
                for i, url in enumerate(urls):
                    if url.strip():
                        pick_text = lines[i] if i < len(lines) else f"Pick #{i+1}"

                        # Extract the timestamp (matches ?t=58s, &t=1m2s, ?t=123, etc.)
                        time_match = re.search(r'[?&]t=([0-9hms]+)', url)
                        timestamp_suffix = ""

                        if time_match:
                            raw_t = time_match.group(1)
                            total_seconds = 0

                            # Parse pure seconds vs combined formats (139 vs 1m2s)
                            if raw_t.isdigit():
                                total_seconds = int(raw_t)
                            else:
                                h_match = re.search(r'(\d+)h', raw_t)
                                m_match = re.search(r'(\d+)m', raw_t)
                                s_match = re.search(r'(\d+)s', raw_t)
                                if h_match:
                                    total_seconds += int(h_match.group(1)) * 3600
                                if m_match:
                                    total_seconds += int(m_match.group(1)) * 60
                                if s_match:
                                    total_seconds += int(s_match.group(1))

                            # Format into MM:SS or H:MM:SS
                            hours, remainder = divmod(total_seconds, 3600)
                            minutes, seconds = divmod(remainder, 60)

                            if hours > 0:
                                formatted_time = f"{hours}:{minutes:02d}:{seconds:02d}"
                            else:
                                formatted_time = f"{minutes}:{seconds:02d}"

                            # The leading space is explicitly added here
                            timestamp_suffix = f" (starts at {formatted_time})"

                        editor_buffer.write(f"{pick_text}\n-> {url}{timestamp_suffix}\n\n")

    return stats_buffer.getvalue(), editor_buffer.getvalue()


def _newest_that_fit(editions: list[str]) -> str:
    """As many whole editions as an embed can hold, from the first."""
    shown = editions[0][:MAX_EMBED_LENGTH]
    for text in editions[1:]:
        if len(shown) + len(text) + 2 > MAX_EMBED_LENGTH:
            break
        shown += f"\n\n{text}"
    return shown


@discord.app_commands.command(name='my-listening-to-picks',
                              description="See everything you've previously picked for What Are You Listening To?")
async def my_listening_to_picks(interaction: discord.Interaction):
    """Shows the member (only them) their own lists, newest first. All of them are attached once they don't fit."""
    await interaction.response.defer(ephemeral=True)

    picks = [(edition(name), text) for name, text in get_user_lists(interaction.user.id) if is_waylt(name)]
    if not picks:
        await interaction.followup.send("You haven't sent any picks for What Are You Listening To? yet.",
                                        ephemeral=True)
        return

    editions = [f"**{name}**\n{discord.utils.escape_markdown(text)}" for name, text in picks]
    embed = discord.Embed(title="Your What Are You Listening To? picks", description=_newest_that_fit(editions),
                          color=discord.Color.gold())
    if embed.description == "\n\n".join(editions):
        await interaction.followup.send(embed=embed, ephemeral=True)
        return
    embed.set_footer(text="Your older picks are in the file.")
    everything = "\n\n".join(f"{name}\n{text}" for name, text in picks)
    await interaction.followup.send(
        embed=embed, file=text_file(everything, "my_listening_to_picks.txt"), ephemeral=True)
