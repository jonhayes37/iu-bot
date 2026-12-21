"""The final Top 100 songs of each year: uploading a ranking, and public commands to look back at them."""

from typing import Literal

import discord
from discord import app_commands

from db.top_songs import ChartSong, get_top_100_songs, save_top_100
from services.top_100 import LONGEST_RANKING, RankingFileError, read_ranking
from services.top_100_history import (
    artist_history, find_artist, leaderboard, matching_artists, number_ones, point_leaders, year_chart, years_of
)
from ui.results import refuse, show_results
from utils.discord_files import text_file
from utils.end_of_year import get_festivities_year
from utils.validation import admin_only

FIRST_YEAR = 2020               # the first year with lists
MAX_FILE_SIZE = 100_000         # bytes; a full ranking is about 4,000
MAX_PROBLEMS_SHOWN = 10
MAX_MESSAGE_LENGTH = 2000
MAX_SUGGESTIONS = 25
MAX_NAME_LENGTH = 100           # the longest value a suggestion can carry
FILE_NAME = "top_100.txt"
NO_RANKINGS_YET = "There are no Top 100 rankings yet."
POINTS_NOTE = "The number after each song is its points. Ties were settled by a tiebreaker or a random draw."

Places = Literal["1-25", "26-50", "51-75", "76-100", "All"]


async def year_autocomplete(_: discord.Interaction, current: str):
    """Suggests the years with a ranking, newest first."""
    return [app_commands.Choice(name=str(year), value=year) for year in years_of(get_top_100_songs())
            if str(current) in str(year)][:MAX_SUGGESTIONS]


async def artist_autocomplete(_: discord.Interaction, current: str):
    """Suggests the artists who have charted, most songs first."""
    return [app_commands.Choice(name=name, value=name) for name in matching_artists(get_top_100_songs(), current)
            if len(name) <= MAX_NAME_LENGTH][:MAX_SUGGESTIONS]


async def _has_ranking(interaction: discord.Interaction, songs: list[ChartSong], year: int | None) -> bool:
    """Whether there is a ranking for the year (or any, for None). If not, the user is told which years there are."""
    years = years_of(songs)
    if years and year in (None, *years):
        return True
    await refuse(interaction, f"There is no Top 100 for {year}. There is for: {', '.join(map(str, years))}."
                 if years else NO_RANKINGS_YET)
    return False


@app_commands.command(name='top-100', description="See our top songs for a year")
@app_commands.describe(year="The year", places="Which part of the Top 100 to show")
@app_commands.autocomplete(year=year_autocomplete)
async def top_100(interaction: discord.Interaction, year: int, places: Places = "1-25"):
    songs = get_top_100_songs()
    if not await _has_ranking(interaction, songs, year):
        return
    first, last = (1, LONGEST_RANKING) if places == "All" else map(int, places.split("-"))
    lines = year_chart(songs, year, first, last)
    if not lines:
        await refuse(interaction, f"The {year} ranking doesn't go down to place {first}.")
        return
    title = f"Top {last} songs of {year}" if first == 1 else f"Top songs of {year}: {first} to {last}"
    has_points = any(song.points is not None for song in songs if song.year == year)
    await show_results(interaction, title, lines, FILE_NAME, POINTS_NOTE if has_points else None)


@app_commands.command(name='top-100-artist', description="See an artist's songs in every year's Top 100")
@app_commands.describe(artist="The artist (start typing their name)")
@app_commands.autocomplete(artist=artist_autocomplete)
async def top_100_artist(interaction: discord.Interaction, artist: app_commands.Range[str, 1, MAX_NAME_LENGTH]):
    songs = get_top_100_songs()
    if not await _has_ranking(interaction, songs, None):
        return
    name = find_artist(songs, artist)
    if name is None:
        await refuse(interaction, f"**{artist}** hasn't had a song in a Top 100. Check the spelling, or pick from "
                                  "the list as you type.")
        return
    await show_results(interaction, f"{name} in the Top 100", artist_history(songs, name), FILE_NAME)


@app_commands.command(name='top-100-artists', description="See which artists have had the most Top 100 songs")
@app_commands.describe(year="Only this year (every year if you don't choose)")
@app_commands.autocomplete(year=year_autocomplete)
async def top_100_artists(interaction: discord.Interaction, year: int | None = None):
    songs = get_top_100_songs()
    if not await _has_ranking(interaction, songs, year):
        return
    chosen = [song for song in songs if year in (None, song.year)]
    await show_results(interaction, f"Most Top 100 songs {f'in {year}' if year else 'of all time'}",
                       leaderboard(chosen), FILE_NAME, "Songs by members and sub-units count for their group too.")


@app_commands.command(name='top-100-artist-points',
                      description="See which artists have the most Top 100 points of all time")
async def top_100_artist_points(interaction: discord.Interaction):
    songs = get_top_100_songs()
    if await _has_ranking(interaction, songs, None):
        await show_results(interaction, "Most Top 100 points of all time", point_leaders(songs), FILE_NAME,
                           "Every year, a song scores 100 points at #1 down to 1 at #100. Songs by members and "
                           "sub-units count for their group too, and everyone in a collaboration gets its points.")


@app_commands.command(name='top-100-number-ones', description="See the #1 song of every year")
async def top_100_number_ones(interaction: discord.Interaction):
    songs = get_top_100_songs()
    if await _has_ranking(interaction, songs, None):
        await show_results(interaction, "Number ones", number_ones(songs), FILE_NAME)


@app_commands.command(name='top-100-set',
                      description="[Admin] Save a year's final Top 100. Everyone can see it straight away.")
@app_commands.describe(year="The year of the ranking",
                       file="A text file with lines like: 26. Dayoung (WJSN) // What's a girl to do | 40")
@admin_only
async def top_100_set(interaction: discord.Interaction, year: int, file: discord.Attachment):
    latest = get_festivities_year()
    if not FIRST_YEAR <= year <= latest:
        await refuse(interaction, f"The year has to be from {FIRST_YEAR} to {latest}.")
        return
    if file.size > MAX_FILE_SIZE:
        await refuse(interaction, "That file is too big to be a Top 100.")
        return

    await interaction.response.defer(ephemeral=True)
    try:
        ranking = read_ranking(year, (await file.read()).decode("utf-8-sig"))
    except UnicodeDecodeError:
        await interaction.followup.send("❌ That isn't a text file. Save it as plain text (UTF-8) and try again.")
        return
    except RankingFileError as ex:
        shown = "\n".join(f"• {problem[:150]}" for problem in ex.problems[:MAX_PROBLEMS_SHOWN])
        more = len(ex.problems) - MAX_PROBLEMS_SHOWN
        await interaction.followup.send(f"❌ Nothing was saved. Fix these and upload it again:\n{shown}"
                                        + (f"\n…and {more} more." if more > 0 else ""))
        return

    replaced = save_top_100(year, ranking.songs)
    intro = (f"✅ **Saved the {year} Top 100** ({len(ranking.songs)} songs)"
             f"{', instead of the one saved before' if replaced else ''}. Everyone can see it with `/top-100`.\n"
             "Who each song counts for is in the file.")
    notes = "\n".join(ranking.notes)
    details = "\n".join(map(_credits_line, ranking.songs))
    message = f"{intro}\n\n{notes}".strip()
    if len(message) > MAX_MESSAGE_LENGTH:
        message, details = f"{intro} Start with the notes at the top.", f"{notes}\n\n{details}"
    await interaction.followup.send(message, file=text_file(details, f"{year}_top_100.txt"))


def _credits_line(song: ChartSong) -> str:
    """A saved song with the artists it counts for, so the admin can check how it was read."""
    related = f" (related: {', '.join(song.artists.related)})" if song.artists.related else ""
    return f"{song.place}. {song.artist} // {song.title} → {', '.join(song.artists.credited)}{related}"
