"""How the look-back commands (past HMAs and Top 100s) reply."""

import discord

from utils.discord_files import text_file

# What an embed's description can hold; anything longer is sent as a file
MAX_EMBED_LENGTH = 4096


async def refuse(interaction: discord.Interaction, text: str):
    """Tells only the user what's wrong."""
    await interaction.response.send_message(f"❌ {text}", ephemeral=True)


async def show_results(interaction: discord.Interaction, title: str, lines: list[str], filename: str,
                       footer: str | None = None):
    """Posts the results for everyone to see."""
    text = "\n".join(lines)
    if len(text) <= MAX_EMBED_LENGTH:
        embed = discord.Embed(title=title, description=text, color=discord.Color.gold())
        if footer:
            embed.set_footer(text=footer)
        await interaction.response.send_message(embed=embed)
        return
    # Uploading the file can take longer than the 3 seconds Discord allows for a first response
    await interaction.response.defer()
    text = f"{title}\n\n{text}" + (f"\n\n{footer}" if footer else "")
    await interaction.followup.send(f"**{title}** is in the file.", file=text_file(text, filename))
