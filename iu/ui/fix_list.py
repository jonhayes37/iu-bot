"""The button on a refused list that reopens the form with what the member typed."""

from collections.abc import Awaitable, Callable

import discord

from ui.base import SafeView


class FixListView(SafeView):
    """
    One button that reopens a form. Discord can't show a form again straight after it is submitted, so a
    refused list comes back with this. reopen answers the button's click with the form, filled in.

    It never times out, but the typed text is only in memory: after a restart the button does nothing, so
    the message it is on should have the text attached too.
    """

    def __init__(self, label: str, reopen: Callable[[discord.Interaction], Awaitable[None]]):
        super().__init__(timeout=None)
        self._reopen = reopen
        self.fix.label = label

    @discord.ui.button(style=discord.ButtonStyle.primary, emoji="✏️")
    async def fix(self, interaction: discord.Interaction, _: discord.ui.Button):
        await self._reopen(interaction)
