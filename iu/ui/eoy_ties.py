"""Where the admin picks who won the end of year ties that the ballots can't settle."""

import functools

import discord

from services.end_of_year_winners import Tie, settle_tie
from ui.base import SafeView

# A message holds 5 rows: 4 menus and the button. /end-of-year-close asks about any others when run again.
MAX_TIES = 4
# What a menu's placeholder and an option's label can show
MAX_LABEL_LENGTH = 100


class TiebreakView(SafeView):
    """One menu per tie, and a button that records the choices. A tie left alone can be settled later."""

    def __init__(self, year: int, ties: list[Tie]):
        super().__init__(timeout=None)
        self.year = year
        self.ties = ties[:MAX_TIES]
        self.chosen: list[list[str]] = [[] for _ in self.ties]
        for row, tie in enumerate(self.ties):
            exactly = tie.places if tie.category_id is None else 1
            hint = f"choose {tie.places}" if tie.category_id is None else "choose the winner, or several to share it"
            # Values are positions: a nominee's name can be longer than a value may be
            select = discord.ui.Select(
                placeholder=f"{tie.title}: {hint}"[:MAX_LABEL_LENGTH], row=row,
                min_values=exactly, max_values=tie.places,
                options=[discord.SelectOption(label=name[:MAX_LABEL_LENGTH], value=str(i))
                         for i, name in enumerate(tie.names)])
            select.callback = functools.partial(self._choose, row, select)
            self.add_item(select)

    async def _choose(self, row: int, select: discord.ui.Select, interaction: discord.Interaction):
        self.chosen[row] = [self.ties[row].names[int(value)] for value in select.values]
        for option in select.options:
            option.default = option.value in select.values
        await interaction.response.edit_message(view=self)

    @discord.ui.button(label="Save winners", style=discord.ButtonStyle.success, row=MAX_TIES)
    async def btn_save(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not any(self.chosen):
            await interaction.response.send_message("❌ Choose a winner in at least one menu first.", ephemeral=True)
            return

        lines = []
        for tie, chosen in zip(self.ties, self.chosen):
            if not chosen:
                lines.append(f"⏳ **{tie.title}** is still tied. Run `/end-of-year-close` again to settle it.")
            elif settle_tie(self.year, tie, chosen):
                lines.append(f"✅ **{tie.title}**: {', '.join(chosen)}")
            else:
                lines.append(f"ℹ️ **{tie.title}** had already been settled, so nothing changed.")
        await interaction.response.edit_message(content="\n".join(lines), view=None)
