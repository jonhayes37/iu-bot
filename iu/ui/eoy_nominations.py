"""UI elements for end of year nominations"""
import logging
from itertools import groupby

import discord
from ui.base import SafeModal, report_interaction_error, reports_errors
from ui.end_of_year import refuse_if_closed
from ui.fix_list import FixListView
from ui.hma_nominations import HMANominationsButton
from db.hall_of_fame import Inductee, get_hall_of_famers, get_hof_nomination, save_hof_nomination
from db.top_songs import save_top_songs, get_user_top_songs
from utils.discord_files import text_file
from utils.songs import find_repeats
from utils.validation import sanitize_list

logger = logging.getLogger('iu-bot')

# The most text a modal's text display can hold
MAX_TEXT_DISPLAY_LENGTH = 4000
# How many repeated songs the Top 25 form lists, and how much of each, so the reply fits in 2000 characters
MAX_REPEATS_SHOWN = 10
MAX_REPEAT_LENGTH = 80


def repeated_songs_problems(top_25: str, honourable_mentions: str) -> list[str]:
    """What to tell a member about each song their cleaned lists have more than once (empty if none)."""
    repeats = find_repeats({"Top 25": top_25, "Honourable Mentions": honourable_mentions})
    problems = [f"**{song[:MAX_REPEAT_LENGTH]}** is on your lists more than once: {', '.join(places)}."
                for song, places in repeats[:MAX_REPEATS_SHOWN]]
    if len(repeats) > MAX_REPEATS_SHOWN:
        problems.append(f"…and {len(repeats) - MAX_REPEATS_SHOWN} more repeated songs.")
    return problems


def hall_of_famers_text(inductees: list[Inductee]) -> str | None:
    """
    The Hall of Fame so far, one line per year (oldest first), for the top of the nominations form.
    None when nobody has been inducted. Years that don't fit are left off the end, with a note.
    """
    if not inductees:
        return None
    by_year = sorted(inductees, key=lambda inductee: inductee.year_inducted)
    lines = [f"**{year}:** " + ", ".join(inductee.name for inductee in group)
             for year, group in groupby(by_year, key=lambda inductee: inductee.year_inducted)]
    text = "🏛️ **Already in the Hall of Fame**:"
    cut_note = "\n…and more (too many to list)"
    for line in lines:
        if len(text) + 1 + len(line) + len(cut_note) > MAX_TEXT_DISPLAY_LENGTH:
            return text + cut_note
        text += "\n" + line
    return text


class Top25Modal(SafeModal):
    """Modal for submitting top songs of the year and honourable mentions"""
    def __init__(self, year: int, existing_t25: str = None, existing_hms: str = None):
        # Set the modal title dynamically
        super().__init__(title=f'{year} End of Year: Top 25 Songs')
        self.year = year

        # Define TextInputs inside init so we can use the year variable
        self.top_25 = discord.ui.TextInput(
            label=f'Your {self.year} Top 25 Songs',
            style=discord.TextStyle.paragraph,
            placeholder="1. Berry Good // Don't Believe\n2. SNSD // Into the New World\n...",
            default=existing_t25,
            required=True,
            max_length=4000
        )
        self.hms = discord.ui.TextInput(
            label='3 Honourable Mentions',
            style=discord.TextStyle.paragraph,
            placeholder="1. IU // Blueming\n2. IVE // All Night\n...",
            default=existing_hms,
            required=True,
            max_length=1000
        )

        # Add the inputs to the modal
        self.add_item(self.top_25)
        self.add_item(self.hms)

    # pylint: disable=arguments-differ
    async def on_submit(self, interaction: discord.Interaction):
        if await refuse_if_closed(interaction, self.year):
            return

        raw_t25 = self.top_25.value
        raw_hms = self.hms.value

        # Run Validation
        is_valid_t25, err_t25, clean_t25, urls_t25 = sanitize_list(raw_t25, 25, "Top 25")
        is_valid_hms, err_hms, clean_hms, urls_hms = sanitize_list(raw_hms, 3, "honourable mentions")

        problems = [error for error in (err_t25, err_hms) if error]
        if is_valid_t25 and is_valid_hms:
            problems = repeated_songs_problems(clean_t25, clean_hms)

        # Handle Failures gracefully so they don't lose their text
        if problems:
            error_intro = (
                "❌ **Submission Failed** ❌\n"
                + "\n".join(problems) + "\n\n"
                "Don't panic! Click **Fix my lists** to reopen the form with everything you typed. Your lists are "
                "also attached below, in case the button stops working."
            )

            # Attach the lists instead of pasting them: Discord limits messages to 2000 characters
            files = [text_file(raw_t25, "top_25.txt")]
            if raw_hms.strip():
                files.append(text_file(raw_hms, "honourable_mentions.txt"))

            async def reopen(click: discord.Interaction):
                if not await refuse_if_closed(click, self.year):
                    await click.response.send_modal(Top25Modal(self.year, raw_t25, raw_hms))

            await interaction.response.send_message(
                error_intro, files=files, view=FixListView("Fix my lists", reopen), ephemeral=True)
            return

        # Save to Database
        user_id = interaction.user.id
        username = interaction.user.display_name

        save_top_songs(
            self.year, user_id, username,
            raw_t25, clean_t25, urls_t25,
            raw_hms, clean_hms, urls_hms
        )

        embed = discord.Embed(
            title=f"🎵 {self.year} Top 25 Submitted!",
            description=f"Your **Top 25 Songs of {self.year}** has been submitted!\n\n"
                "Need to make a change? Just click the button again to edit your submission!",
            color=discord.Color.green()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # pylint: disable=arguments-differ
    async def on_error(self, interaction: discord.Interaction, error: Exception):
        # Hand the lists back so a failed save never costs the user what they typed
        await report_interaction_error(interaction, error, keep_text={
            "top_25.txt": self.top_25.value, "honourable_mentions.txt": self.hms.value})


class HoFModal(SafeModal):
    """Modal for submitting Hall of Fame nominations, listing who is already in so they aren't nominated again"""
    def __init__(self, year: int, existing_text: str = None, hall_of_famers: list[Inductee] | None = None):
        super().__init__(title=f'{year} Hall of Fame Nominations')
        self.year = year

        already_in = hall_of_famers_text(hall_of_famers or [])
        if already_in:
            self.add_item(discord.ui.TextDisplay(already_in))

        self.hof_text = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            placeholder="BTS\nGirls' Generation\nSeventeen\n...",
            default=existing_text,
            required=True,
            max_length=4000
        )
        # Titled with a Label (Discord's current way for modal boxes, as the HMA forms do), below the list
        self.hof_label = discord.ui.Label(text=f'Who should be inducted in {self.year}?', component=self.hof_text)
        self.add_item(self.hof_label)

    # pylint: disable=arguments-differ
    async def on_submit(self, interaction: discord.Interaction):
        if await refuse_if_closed(interaction, self.year):
            return

        save_hof_nomination(
            self.year,
            interaction.user.id,
            interaction.user.display_name,
            self.hof_text.value
        )
        embed = discord.Embed(
            title="🏛️ HallyU Hall of Fame Nominations Submitted!",
            description=f"Your nominees for the **{self.year} HallyU Hall of Fame** have been recorded.\n\n"
                        "Need to make a change? Just click the button again to edit your submission!",
            color=discord.Color.gold()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # pylint: disable=arguments-differ
    async def on_error(self, interaction: discord.Interaction, error: Exception):
        await report_interaction_error(interaction, error, keep_text={"hall_of_fame.txt": self.hof_text.value})


class Top25Button(discord.ui.DynamicItem[discord.ui.Button], template=r"btn_top25_(?P<year>\d+)"):
    """Opens the Top 25 form. The year is part of the button's ID, so it works on any year's hub."""

    def __init__(self, year: int):
        super().__init__(discord.ui.Button(
            label=f"Top 25 Songs of {year}", style=discord.ButtonStyle.primary,
            custom_id=f"btn_top25_{year}", emoji="🎵"))
        self.year = year

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item, match, /):
        return cls(int(match["year"]))

    @reports_errors
    async def callback(self, interaction: discord.Interaction):
        if await refuse_if_closed(interaction, self.year):
            return

        existing_data = get_user_top_songs(self.year, interaction.user.id)
        t25_text = existing_data['top_25_raw'] if existing_data else None
        hms_text = existing_data['hms_raw'] if existing_data else None
        await interaction.response.send_modal(
            Top25Modal(year=self.year, existing_t25=t25_text, existing_hms=hms_text)
        )


class HallOfFameNominationButton(discord.ui.DynamicItem[discord.ui.Button], template=r"btn_nom_hof_(?P<year>\d+)"):
    """Opens the Hall of Fame nominations form."""

    def __init__(self, year: int):
        super().__init__(discord.ui.Button(
            label=f"{year} HallyU Hall of Fame", style=discord.ButtonStyle.primary,
            custom_id=f"btn_nom_hof_{year}", emoji="🏛️"))
        self.year = year

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item, match, /):
        return cls(int(match["year"]))

    @reports_errors
    async def callback(self, interaction: discord.Interaction):
        if await refuse_if_closed(interaction, self.year):
            return

        existing_text = get_hof_nomination(self.year, interaction.user.id)
        await interaction.response.send_modal(HoFModal(
            year=self.year, existing_text=existing_text, hall_of_famers=get_hall_of_famers()))


class EOYNominationsHub(discord.ui.View):
    """
    The end of year nominations message. Its buttons are dynamic items (registered once when the bot
    starts) that read the year from their own ID, so hubs from any year keep working across restarts.
    `closed` greys the buttons out, for /end-of-year-close.
    """

    def __init__(self, year: int, closed: bool = False):
        super().__init__(timeout=None)
        for button in (Top25Button(year), HMANominationsButton(year), HallOfFameNominationButton(year)):
            button.item.disabled = closed
            self.add_item(button)
