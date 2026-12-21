"""Looking back at past HallyU Music Awards: public commands anyone can use."""

import discord
from discord import app_commands

from db.hmas import PastWin, get_past_wins
from services.hma_history import (
    artist_history, artist_year, award_history, award_results, find_artist, find_award, matching_artists,
    matching_awards, year_winners, years_of
)
from utils.discord_files import text_file

# What an embed's description can hold; anything longer is sent as a file
MAX_EMBED_LENGTH = 4096
MAX_SUGGESTIONS = 25
# The longest value a suggestion can carry
MAX_NAME_LENGTH = 100
NO_RESULTS_YET = "There are no HMA results yet."

Name = app_commands.Range[str, 1, MAX_NAME_LENGTH]


async def award_autocomplete(_: discord.Interaction, current: str):
    """Suggests the awards that have been given, retired ones too."""
    return [app_commands.Choice(name=name[:100], value=category_id)
            for category_id, name in matching_awards(get_past_wins(), current)[:MAX_SUGGESTIONS]]


async def artist_autocomplete(_: discord.Interaction, current: str):
    """Suggests the artists who have won, most wins first."""
    return [app_commands.Choice(name=name, value=name) for name in matching_artists(get_past_wins(), current)
            if len(name) <= MAX_NAME_LENGTH][:MAX_SUGGESTIONS]


async def year_autocomplete(interaction: discord.Interaction, current: str):
    """Suggests the years with results, newest first: only those of the award, once one is chosen."""
    wins = get_past_wins()
    award = find_award(wins, getattr(interaction.namespace, "award", None) or "")
    years = years_of(win for win in wins if award in (None, win.category_id))
    return [app_commands.Choice(name=str(year), value=year)
            for year in years if str(current) in str(year)][:MAX_SUGGESTIONS]


async def _refuse(interaction: discord.Interaction, text: str):
    await interaction.response.send_message(f"❌ {text}", ephemeral=True)


async def _show(interaction: discord.Interaction, title: str, lines: list[str]):
    """Posts the results for everyone to see."""
    text = "\n".join(lines)
    if len(text) <= MAX_EMBED_LENGTH:
        await interaction.response.send_message(
            embed=discord.Embed(title=title, description=text, color=discord.Color.gold()))
        return
    # Uploading the file can take longer than the 3 seconds Discord allows for a first response
    await interaction.response.defer()
    await interaction.followup.send(f"**{title}** is in the file.", file=text_file(f"{title}\n\n{text}", "hmas.txt"))


async def _find_award(interaction: discord.Interaction, wins: list[PastWin], award: str) -> str | None:
    """The award's ID, or None after telling the user there's no such award."""
    found = find_award(wins, award)
    if found is None:
        await _refuse(interaction, f"There are no results for an award called **{award}**. "
                                   "Pick one from the list as you type.")
    return found


async def _find_artist(interaction: discord.Interaction, wins: list[PastWin], artist: str) -> str | None:
    """The artist's name, or None after telling the user nobody by that name has been nominated."""
    found = find_artist(wins, artist)
    if found is None:
        await _refuse(interaction, f"I can't find **{artist}** in the HMAs. Check the spelling, or pick from the "
                                   "list as you type.")
    return found


async def _find_year(interaction: discord.Interaction, wins: list[PastWin], year: int | None,
                     what: str = "HMA") -> int | None:
    """The year asked for (the latest if none was), or None after telling the user it has no results."""
    years = years_of(wins)
    if not years:
        await _refuse(interaction, NO_RESULTS_YET)
        return None
    if year is None or year in years:
        return year or years[0]
    await _refuse(interaction, f"There are no {what} results for {year}. "
                               f"There are for: {', '.join(map(str, years))}.")
    return None


@app_commands.command(name='hma-results', description="See the full results for an award in a given year")
@app_commands.describe(award="The award (start typing its name)", year="The awards year")
@app_commands.autocomplete(award=award_autocomplete, year=year_autocomplete)
async def hma_results(interaction: discord.Interaction, award: Name, year: int | None = None):
    wins = get_past_wins()
    category_id = await _find_award(interaction, wins, award)
    if category_id is None:
        return
    given = [win for win in wins if win.category_id == category_id]
    year = await _find_year(interaction, given, year, given[0].award)
    if year is None:
        return
    await _show(interaction, f"{year} {given[0].award}", award_results(wins, category_id, year))


@app_commands.command(name='hma-winners', description="See every HMA winner from one year")
@app_commands.describe(year="The awards year")
@app_commands.autocomplete(year=year_autocomplete)
async def hma_winners(interaction: discord.Interaction, year: int | None = None):
    wins = get_past_wins()
    year = await _find_year(interaction, wins, year)
    if year is None:
        return
    await _show(interaction, f"{year} HallyU Music Awards winners", year_winners(wins, year))


@app_commands.command(name='hma-award-history', description="See a specific award's winners each year")
@app_commands.describe(award="The award (start typing its name)")
@app_commands.autocomplete(award=award_autocomplete)
async def hma_award_history(interaction: discord.Interaction, award: Name):
    wins = get_past_wins()
    category_id = await _find_award(interaction, wins, award)
    if category_id is None:
        return
    name = next(win.award for win in wins if win.category_id == category_id)
    await _show(interaction, f"{name} winners", award_history(wins, category_id))


@app_commands.command(name='hma-artist', description="See an artist's HMA history")
@app_commands.describe(artist="The artist (start typing their name)")
@app_commands.autocomplete(artist=artist_autocomplete)
async def hma_artist(interaction: discord.Interaction, artist: Name):
    wins = get_past_wins()
    name = await _find_artist(interaction, wins, artist)
    if name is None:
        return
    await _show(interaction, f"{name} at the HMAs", artist_history(wins, name) or ["No wins yet."])


@app_commands.command(name='hma-artist-year', description="See the HMAs an artist won in a given year")
@app_commands.describe(artist="The artist (start typing their name)",
                       year="The awards year")
@app_commands.autocomplete(artist=artist_autocomplete, year=year_autocomplete)
async def hma_artist_year(interaction: discord.Interaction, artist: Name, year: int | None = None):
    wins = get_past_wins()
    name = await _find_artist(interaction, wins, artist)
    if name is None:
        return
    year = await _find_year(interaction, wins, year)
    if year is None:
        return
    await _show(interaction, f"{name} at the {year} HMAs", artist_year(wins, name, year) or ["No wins this year."])
