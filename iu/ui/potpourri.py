"""K-Potpourri: the post and form members send their picks with, and the admin's view that makes the playlist."""

import asyncio
import logging
from collections.abc import Iterable, Mapping, Sequence

import discord

from config import Channel
from db.potpourri import (
    Pick, VideoStatus, get_event, get_picks, get_playlist_videos, open_event, save_picks, set_picks_post
)
from services.admin_dm import dm_admin
from services.potpourri import MAX_PICKS, check_picks, close_picks, fill_playlist, shown_title, video_url
from ui.base import SafeModal, SafeView, report_interaction_error, reports_errors
from ui.fix_list import FixListView
from utils.discord_files import text_file
from utils.potpourri import not_in_order, playlist_members

logger = logging.getLogger('iu-bot')

# Discord allows 25 options in a menu
MEMBERS_PER_MENU = 25
MAX_LISTED = 10
COLOUR = discord.Color.purple()
# Follow-ups to a command stop working after 15 minutes
VIEW_TIMEOUT_SECONDS = 600

# The new-event announcement and the background check can both find a K-Potpourri without a post
_post_lock = asyncio.Lock()
# The K-Potpourris whose playlist is being filled right now, so running the command again can't add videos twice
_filling: set[int] = set()


def _closed_text(number: int) -> str:
    return f"🔒 Picks for K-Potpourri {number} are closed."


def _name(guild: discord.Guild | None, user_id: int) -> str:
    member = guild.get_member(user_id) if guild else None
    return member.display_name if member else f"User {user_id}"


# --- Sending picks -----------------------------------------------------------------------------

class PicksModal(SafeModal):
    """The form for a member's picks: one YouTube link per line."""

    def __init__(self, number: int, text: str):
        super().__init__(title=f"K-Potpourri {number} picks")
        self.number = number
        self.links = discord.ui.TextInput(
            style=discord.TextStyle.paragraph, default=text or None, required=False, max_length=4000,
            placeholder="https://youtu.be/...\nhttps://youtu.be/...")
        self.add_item(discord.ui.Label(
            text="Your YouTube links",
            # Discord allows 100 characters. The length limit is only a request: nothing checks it
            description=f"One video (Youtube URL) per line, up to {MAX_PICKS}. "
                        "They'll be added in the order you list them. Keep videos under 10 minutes each please!",
            component=self.links))

    # pylint: disable=arguments-differ
    async def on_submit(self, interaction: discord.Interaction):
        text = self.links.value
        had_picks = interaction.user.id in get_picks(self.number)
        if not text.strip():
            saved = save_picks(self.number, interaction.user.id, [])
            await interaction.response.send_message(
                f"🗑️ You have no picks for K-Potpourri {self.number} now. Press the button again to add some."
                if saved else _closed_text(self.number), ephemeral=True)
            if saved and had_picks:
                await _tell_admin(interaction, self.number, "withdrew their picks")
            return

        # YouTube is asked about the videos
        await interaction.response.defer(ephemeral=True, thinking=True)
        checked = await check_picks(self.number, interaction.user.id, text)
        if checked.problems:
            await self._hand_back(interaction, checked.problems)
            return
        if not save_picks(self.number, interaction.user.id, checked.picks):
            await interaction.followup.send(_closed_text(self.number), ephemeral=True)
            return

        count = len(checked.picks)
        lines = [f"✅ Your **{count}** {'pick is' if count == 1 else 'picks are'} in for K-Potpourri {self.number}. "
                 "Press the button again to change them."]
        if checked.repeats:
            lines += ["", "⚠️ Played before. You can keep these, or swap them for something new:"]
            lines += [f"• {repeat}" for repeat in checked.repeats]
        if not checked.looked_up:
            lines += ["", "⚠️ I couldn't reach YouTube to check that your videos exist, so double-check your links."]
        await interaction.followup.send(embed=discord.Embed(description="\n".join(lines), color=COLOUR),
                                        ephemeral=True)
        await _tell_admin(interaction, self.number, "changed their picks" if had_picks else "sent picks")

    async def _hand_back(self, interaction: discord.Interaction, problems: Sequence[str]):
        """Refuses the picks, with a button to reopen the form as they left it and the text attached as a backup."""
        text = self.links.value

        async def reopen(click: discord.Interaction):
            await open_picks_form(click, self.number, typed_text=text)

        lines = ["❌ **Your picks weren't saved.** Fix these and send them again:",
                 *(f"• {problem}" for problem in problems),
                 "", "Your links aren't lost: the button below reopens the form with everything you typed."]
        await interaction.followup.send(
            embed=discord.Embed(description="\n".join(lines), color=discord.Color.red()),
            file=text_file(text, "your_picks.txt"), view=FixListView("Fix my picks", reopen), ephemeral=True)

    # pylint: disable=arguments-differ
    async def on_error(self, interaction: discord.Interaction, error: Exception):
        # Hand the text back so a failed save never costs the member their links
        await report_interaction_error(interaction, error, keep_text={"your_picks.txt": self.links.value})


async def _tell_admin(interaction: discord.Interaction, number: int, action: str):
    """DMs the admin what a member did, and how many videos everyone has sent so far."""
    picks = get_picks(number)
    total = sum(len(theirs) for theirs in picks.values())
    lines = [f"📥 **{interaction.user.display_name}** {action} for **K-Potpourri {number}**!",
             f"Videos so far: **{total}**"]
    lines += [f"• {_name(interaction.guild, user_id)}: {len(picks[user_id])}" for user_id in playlist_members(picks)]
    await dm_admin(interaction.client, "\n".join(lines))


async def open_picks_form(interaction: discord.Interaction, number: int, typed_text: str | None = None):
    """Opens the form, filled in with the member's saved picks, or with typed_text when they are fixing refused ones."""
    event = get_event(number)
    if event is None or event.closed:
        await interaction.response.send_message(_closed_text(number), ephemeral=True)
        return
    saved = get_picks(number).get(interaction.user.id, [])
    await interaction.response.send_modal(
        PicksModal(number, typed_text or "\n".join(video_url(pick.video_id) for pick in saved)))


class SubmitPicksButton(discord.ui.DynamicItem[discord.ui.Button], template=r"potpourri_picks:(?P<number>\d+)"):
    """The button on a K-Potpourri's picks post. The number is part of its ID, so it keeps working after a restart."""

    def __init__(self, number: int, closed: bool = False):
        super().__init__(discord.ui.Button(
            label="Picks Closed" if closed else "Submit Your Picks",
            style=discord.ButtonStyle.secondary if closed else discord.ButtonStyle.primary,
            custom_id=f"potpourri_picks:{number}",
            disabled=closed,
            emoji="🔒" if closed else "🎶"
        ))
        self.number = number

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item, match, /):
        return cls(int(match["number"]))

    @reports_errors
    async def callback(self, interaction: discord.Interaction):
        await open_picks_form(interaction, self.number)


class PicksView(discord.ui.View):
    """The picks post's button. `closed` greys it out."""

    def __init__(self, number: int, closed: bool = False):
        super().__init__(timeout=None)
        self.add_item(SubmitPicksButton(number, closed))


async def ensure_picks_post(guild: discord.Guild, number: int):
    """Posts a K-Potpourri's picks button in #community-events, unless it has one or its picks are closed."""
    async with _post_lock:
        event = get_event(number)
        if event and (event.message_id or event.closed):
            return
        channel = discord.utils.get(guild.text_channels, name=Channel.COMMUNITY_EVENTS)
        if not channel:
            logger.error("Can't post the picks button for K-Potpourri %s: could not find #community-events.", number)
            return

        # Before posting, so the button works as soon as it can be pressed
        open_event(number)
        message = await channel.send(
            f"Submit your picks for **K-Potpourri {number}** here! They'll play in the order you list them, and "
            "you can press the button again to change them.", view=PicksView(number))
        set_picks_post(number, channel.id, message.id)
        logger.info("Posted the picks button for K-Potpourri %s.", number)


async def _grey_out_post(guild: discord.Guild | None, number: int):
    """Turns off the button on the picks post. If that fails the button still refuses, so it is only logged."""
    event = get_event(number)
    channel = guild.get_channel(event.channel_id) if guild and event.channel_id else None
    if channel is None:
        return
    try:
        message = await channel.fetch_message(event.message_id)
        await message.edit(view=PicksView(number, closed=True))
    except discord.HTTPException as ex:
        logger.warning("Could not grey out the picks button for K-Potpourri %s: %s", number, ex)


# --- Making the playlist -----------------------------------------------------------------------

def _bullets(lines: Sequence[str]) -> list[str]:
    """The first few lines as bullets, and how many more there are."""
    more = [f"*...and {len(lines) - MAX_LISTED} more.*"] if len(lines) > MAX_LISTED else []
    return [f"• {line}" for line in lines[:MAX_LISTED]] + more


def preview_embed(number: int, picks: Mapping[int, Sequence[Pick]]) -> discord.Embed:
    """Who has sent picks, in playlist order, for the admin to check before the playlist is made."""
    new = not_in_order(picks)
    members = playlist_members(picks)
    total = sum(len(theirs) for theirs in picks.values())
    lines = [f"**{total}** {'video' if total == 1 else 'videos'} from **{len(members)}** "
             f"{'member' if len(members) == 1 else 'members'}:"]
    lines += [f"• <@{user_id}>: {len(picks[user_id])}{' 🆕' if user_id in new else ''}" for user_id in members]
    if new:
        lines += ["", "🆕 Not in the fixed order yet, so they go last, in a random order."]
    lines += ["", "Choose anyone to skip, then press **Create playlist**. That closes the picks."]
    return discord.Embed(title=f"K-Potpourri {number}", description="\n".join(lines), color=COLOUR)


class PlaylistView(SafeView):
    """Lets the admin leave members out, then makes the playlist."""

    def __init__(self, number: int, title: str, user_ids: Iterable[int], guild: discord.Guild | None):
        super().__init__(timeout=VIEW_TIMEOUT_SECONDS)
        self.number = number
        self.title = title
        self.menus: list[discord.ui.Select] = []
        people = playlist_members(user_ids)
        for start in range(0, len(people), MEMBERS_PER_MENU):
            options = [discord.SelectOption(label=_name(guild, user_id), value=str(user_id))
                       for user_id in people[start:start + MEMBERS_PER_MENU]]
            menu = discord.ui.Select(placeholder="Skip anyone? (optional)", min_values=0, max_values=len(options),
                                     options=options)
            menu.callback = self._chosen
            self.menus.append(menu)
            self.add_item(menu)

    async def _chosen(self, interaction: discord.Interaction):
        # The menus remember what is chosen; it is read when the button is pressed
        await interaction.response.defer()

    @discord.ui.button(label="Create playlist", style=discord.ButtonStyle.primary, row=4)
    async def create(self, interaction: discord.Interaction, _: discord.ui.Button):
        skipped = {int(user_id) for menu in self.menus for user_id in menu.values}
        await interaction.response.edit_message(content="⏳ Making the playlist...", view=None)

        left_out = close_picks(self.number, skipped)
        if left_out is None:
            await interaction.followup.send(
                "❌ No playlist was made: either nobody's picks were left to play, or it has already been started. Run "
                "`/create-potpourri-playlist` again to see where it is.", ephemeral=True)
            return
        await _grey_out_post(interaction.guild, self.number)

        notes = []
        if skipped:
            notes += ["", f"⏭️ Skipped: {', '.join(f'<@{user_id}>' for user_id in sorted(skipped))}"]
        if left_out:
            notes += ["", "🔁 Left out, because another K-Potpourri has played them since they were picked:"]
            notes += _bullets([f"{shown_title(pick)} from <@{user_id}> (K-Potpourri {use.number})"
                               for user_id, pick, use in left_out])
        await finish_playlist(interaction, self.number, self.title, notes)


def _result_embed(guild: discord.Guild | None, number: int, stopped: str | None,
                  notes: Sequence[str]) -> discord.Embed:
    """How the playlist turned out: its link, what YouTube refused, and who to add to the fixed order."""
    videos = get_playlist_videos(number)
    added = sum(video.status is VideoStatus.ADDED for video in videos)
    playlist_id = get_event(number).playlist_id

    lines = [f"Added **{added}/{len(videos)}** videos."]
    if playlist_id:
        lines.append(f"🔗 https://www.youtube.com/playlist?list={playlist_id}")
    if stopped:
        lines += ["", f"⚠️ {stopped}", "The order is saved. Run `/create-potpourri-playlist` again to carry on "
                  "from here."]
    failed = [video for video in videos if video.status is VideoStatus.FAILED]
    if failed:
        lines += ["", "❌ YouTube refused these:"]
        lines += _bullets([f"{shown_title(Pick(video.video_id, video.title))} from <@{video.user_id}>: "
                           f"{video_url(video.video_id)}" for video in failed])
    lines += notes
    new = not_in_order(video.user_id for video in videos)
    if new:
        lines += ["", "🆕 Not in the fixed order yet. To keep their places next time, add them to the end of "
                  "`POTPOURRI_ORDER` in `iu/config.py`:", "```python",
                  *(f"{user_id},  # {_name(guild, user_id)}" for user_id in new), "```"]
    return discord.Embed(title=f"K-Potpourri {number}: {'playlist not finished' if stopped else 'playlist ready'}",
                         description="\n".join(lines), color=discord.Color.orange() if stopped else COLOUR)


async def finish_playlist(interaction: discord.Interaction, number: int, title: str, notes: Sequence[str] = ()):
    """Sends a closed K-Potpourri's waiting videos to YouTube and tells the admin (privately) how it went."""
    if number in _filling:
        await interaction.followup.send(f"⏳ The playlist for K-Potpourri {number} is already being made.",
                                        ephemeral=True)
        return
    _filling.add(number)
    try:
        stopped = await fill_playlist(number, title)
    finally:
        _filling.discard(number)
    await interaction.followup.send(embed=_result_embed(interaction.guild, number, stopped, notes), ephemeral=True)
