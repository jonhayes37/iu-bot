"""Commands for Potpourri"""
import discord
from discord import app_commands

from db.potpourri import VideoStatus, get_event, get_picks, get_playlist_videos, get_unfinished_events
from ui.potpourri import PlaylistView, finish_playlist, preview_embed
from utils.validation import admin_only

# YouTube's limit
MAX_TITLE_LENGTH = 150


@app_commands.command(name='create-potpourri-playlist',
                      description="[Admin] Make a K-Potpourri's YouTube playlist from the picks members sent.")
@app_commands.describe(
    number="Which K-Potpourri, e.g. 37 (the earliest unfinished one by default)",
    playlist_title="The title of the YouTube playlist ('K-Potpourri 37' by default)"
)
@admin_only
async def create_potpourri_playlist(interaction: discord.Interaction,
                                    number: app_commands.Range[int, 1] | None = None,
                                    playlist_title: app_commands.Range[str, 1, MAX_TITLE_LENGTH] | None = None):
    if number is None:
        unfinished = get_unfinished_events()
        if not unfinished:
            await interaction.response.send_message("❌ No K-Potpourri is taking picks right now.", ephemeral=True)
            return
        number = unfinished[0]

    event = get_event(number)
    if event is None:
        await interaction.response.send_message(f"❌ I don't know a K-Potpourri {number}.", ephemeral=True)
        return

    title = playlist_title or f"K-Potpourri {number}"
    if event.closed:
        if any(video.status is VideoStatus.PENDING for video in get_playlist_videos(number)):
            # It stopped partway last time. Adding videos takes a while
            await interaction.response.defer(ephemeral=True)
            await finish_playlist(interaction, number, title)
            return
        await interaction.response.send_message(
            f"✅ The playlist for K-Potpourri {number} is already made: "
            f"https://www.youtube.com/playlist?list={event.playlist_id}", ephemeral=True)
        return

    picks = get_picks(number)
    if not picks:
        await interaction.response.send_message(
            f"❌ Nobody has sent picks for K-Potpourri {number} yet. For another one, use the `number` option.",
            ephemeral=True)
        return

    await interaction.response.send_message(
        embed=preview_embed(number, picks), view=PlaylistView(number, title, picks, interaction.guild), ephemeral=True)
