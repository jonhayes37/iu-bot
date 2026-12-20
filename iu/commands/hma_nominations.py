"""
Members' HMA nominations through the year: a pick saved any time is waiting on their nomination form
when nominations open, and counts as a nomination even if they never open it.
"""

import re
from datetime import datetime, timezone

import discord

from db.hmas import (
    AddNominationResult, UserNomination, add_user_nominations, get_user_nomination_entries, remove_user_nomination
)
from services.hma_categories import active_categories, find_category, matching_categories
from services.youtube import contains_youtube_url
from ui.end_of_year import refuse_if_closed
from ui.hma_nominations import COVER_CATEGORIES, MAX_BOX_LENGTH, MAX_NOMINEE_LENGTH, parse_nominees
from utils.discord_files import text_file
from utils.end_of_year import award_year_for

# What a message can hold; a longer list of nominations is sent as a file
MAX_MESSAGE_LENGTH = 2000
# Several nominees can be added at once, separated by this (commas are left alone: titles like "Love, Money, Fame")
SEPARATOR = "|"
# How much of a list of nominees a reply shows before summarising the rest, so the reply fits in a message
MAX_NAMES_SHOWN_LENGTH = 250
# How much of a nominee that is too long the reply shows
TOO_LONG_SHOWN = 60
# A nomination's menu value is its row ID (a nominee can be longer than the 100 characters a value holds)
NOMINATION_ID = re.compile(r"[0-9]{1,18}")


def _award_year() -> int:
    """The awards year a pick made now counts for (December picks count for the next year's awards)."""
    return award_year_for(datetime.now(timezone.utc))


def _picks_by_category(entries: list[UserNomination]) -> list[tuple[dict, list[UserNomination]]]:
    """The member's picks grouped by active category, in the form's order. Picks in removed categories are left out."""
    grouped: dict[str, list[UserNomination]] = {}
    for entry in entries:
        grouped.setdefault(entry.category_id, []).append(entry)
    return [(category, grouped[category['category_id']])
            for category in active_categories() if category['category_id'] in grouped]


def _nomination_list(year: int, grouped: list[tuple[dict, list[UserNomination]]], bold: bool) -> str:
    """The member's picks under each category's name (in bold for a message, plain for a file)."""
    def heading(text: str) -> str:
        return f"**{text}**" if bold else text

    count = sum(len(picks) for _, picks in grouped)
    categories = 'category' if len(grouped) == 1 else 'categories'
    lines = [f"🏆 {heading(f'Your {year} HMA nominations')} ({count} in {len(grouped)} {categories})"]
    for category, picks in grouped:
        lines += ["", heading(category['name']), *(f"• {pick.text}" for pick in picks)]
    lines += ["", "Add more with `/add-hma-nomination`, remove one with `/remove-hma-nomination`, or edit them "
                  "on the nomination form once it opens."]
    return "\n".join(lines)


async def category_autocomplete(_: discord.Interaction, current: str):
    """Suggests the categories whose name (or ID) contains what the member has typed."""
    return [discord.app_commands.Choice(name=c['name'][:100], value=c['category_id'])
            for c in matching_categories(current)[:25]]


async def own_nomination_autocomplete(interaction: discord.Interaction, current: str):
    """Suggests the member's own picks for this year's awards whose category or text contains what they typed."""
    typed = current.casefold()
    choices = []
    for category, picks in _picks_by_category(get_user_nomination_entries(_award_year(), interaction.user.id)):
        for pick in picks:
            label = f"{category['name']}: {pick.text}"
            if typed in label.casefold():
                choices.append(discord.app_commands.Choice(name=label[:100], value=str(pick.nomination_id)))
    return choices[:25]


def _names(nominees: list[str]) -> str:
    """The nominees in bold, separated by commas, with any past what fits summarised as "and N more"."""
    shown, length = [], 0
    for nominee in nominees:
        if shown and length + len(nominee) > MAX_NAMES_SHOWN_LENGTH:
            return ", ".join(shown) + f" and {len(nominees) - len(shown)} more"
        shown.append(f"**{nominee}**")
        length += len(nominee)
    return ", ".join(shown)


def _add_reply(year: int, category_name: str, outcomes: dict[str, list[str]], hint: bool) -> str:
    """What /add-hma-nomination says: what was saved, then what wasn't and why (each list may be empty)."""
    added = outcomes['added']
    lines = []
    if added:
        lines.append(f"✅ Saved {_names(added)} in **{category_name}** for the {year} HMAs. "
                     f"{'They' if len(added) > 1 else 'It'}'ll be filled in on your nomination form, and "
                     "`/my-hma-nominations` lists everything you've saved.")
    if outcomes['already']:
        lines.append(f"You'd already saved {_names(outcomes['already'])} in **{category_name}**.")
    if outcomes['no_link']:
        lines.append(f"❌ Not saved: {_names(outcomes['no_link'])}. **{category_name}** nominations need a YouTube "
                     "link to the cover, e.g. `Artist - Song https://youtu.be/...`")
    if outcomes['too_long']:
        cut = [f"{nominee[:TOO_LONG_SHOWN]}…" for nominee in outcomes['too_long']]
        lines.append(f"❌ Not saved, over {MAX_NOMINEE_LENGTH} characters: {_names(cut)}")
    if outcomes['full']:
        lines.append(f"❌ Not saved: {_names(outcomes['full'])}. Your **{category_name}** nominations would no longer "
                     f"fit that category's box on the nomination form ({MAX_BOX_LENGTH} characters). Remove one "
                     "with `/remove-hma-nomination` to make room.")
    if hint:
        lines.append(f"💡 That was saved as one nominee. To add several at once, separate them with `{SEPARATOR}`, "
                     "e.g. `IVE | BABYMONSTER | KiiiKiii` (remove this one with `/remove-hma-nomination`).")
    return "\n".join(lines)


@discord.app_commands.command(name='add-hma-nomination',
                              description="Save a nomination for the HMAs")
@discord.app_commands.describe(
    category="The award category (start typing its name)",
    nomination="The nominee(s). Separate multiple with | (e.g. 'IVE | aespa'). Covers need a YouTube link",
)
@discord.app_commands.autocomplete(category=category_autocomplete)
async def add_hma_nomination(interaction: discord.Interaction, category: str,
                             nomination: discord.app_commands.Range[str, 1, MAX_BOX_LENGTH]):
    found = find_category(category)
    if found is None:
        await interaction.response.send_message(
            f"❌ There's no HMA category called **{category[:100]}**. Pick one from the list as you type.",
            ephemeral=True)
        return

    # Repeats and list markers are dropped, as on the form
    nominees = parse_nominees(nomination.replace(SEPARATOR, "\n"))
    if not nominees:
        await interaction.response.send_message(
            f"❌ Type who or what you're nominating (separate several with `{SEPARATOR}`).", ephemeral=True)
        return

    is_cover = found['category_id'] in COVER_CATEGORIES
    outcomes: dict[str, list[str]] = {'added': [], 'already': [], 'no_link': [], 'too_long': [], 'full': []}
    to_add = []
    for nominee in nominees:
        if len(nominee) > MAX_NOMINEE_LENGTH:
            outcomes['too_long'].append(nominee)
        elif is_cover and not contains_youtube_url(nominee):
            outcomes['no_link'].append(nominee)
        else:
            to_add.append(nominee)

    year = _award_year()
    if await refuse_if_closed(interaction, year):
        return

    results = add_user_nominations(year, interaction.user.id, found['category_id'], to_add, MAX_BOX_LENGTH)
    if AddNominationResult.NO_SUCH_CATEGORY in results:
        await interaction.response.send_message(
            f"❌ **{found['name']}** was just removed from the HMAs, so it can't be nominated for.", ephemeral=True)
        return
    keys = {AddNominationResult.ADDED: 'added', AddNominationResult.ALREADY_NOMINATED: 'already',
            AddNominationResult.CATEGORY_FULL: 'full'}
    for nominee, result in zip(to_add, results):
        outcomes[keys[result]].append(nominee)

    # One nominee with commas in it may have been meant as several
    hint = (SEPARATOR not in nomination and not is_cover and len(outcomes['added']) == 1
            and "," in outcomes['added'][0])
    await interaction.response.send_message(_add_reply(year, found['name'], outcomes, hint),
                                            ephemeral=True, suppress_embeds=True)


@discord.app_commands.command(name='my-hma-nominations',
                              description="See the HMA nominations you've saved for this year's awards")
async def my_hma_nominations(interaction: discord.Interaction):
    year = _award_year()
    grouped = _picks_by_category(get_user_nomination_entries(year, interaction.user.id))
    if not grouped:
        await interaction.response.send_message(
            f"You haven't saved any nominations for the {year} HMAs yet. Add one with `/add-hma-nomination`.",
            ephemeral=True)
        return

    text = _nomination_list(year, grouped, bold=True)
    if len(text) <= MAX_MESSAGE_LENGTH:
        await interaction.response.send_message(text, ephemeral=True, suppress_embeds=True)
        return
    # Uploading the file can take longer than the 3 seconds Discord allows for a first response
    await interaction.response.defer(ephemeral=True)
    await interaction.followup.send(
        f"🏆 Your {year} HMA nominations are in the file.",
        file=text_file(_nomination_list(year, grouped, bold=False), f"{year}_my_hma_nominations.txt"), ephemeral=True)


@discord.app_commands.command(name='remove-hma-nomination',
                              description="Remove one of the HMA nominations you've saved for this year's awards")
@discord.app_commands.describe(nomination="The nomination to remove (start typing its category or name)")
@discord.app_commands.autocomplete(nomination=own_nomination_autocomplete)
async def remove_hma_nomination(interaction: discord.Interaction, nomination: str):
    year = _award_year()
    if await refuse_if_closed(interaction, year):
        return

    removed = None
    if NOMINATION_ID.fullmatch(nomination):
        removed = remove_user_nomination(year, interaction.user.id, int(nomination))
    if removed is None:
        await interaction.response.send_message(
            f"❌ That isn't one of your saved {year} HMA nominations. Pick one from the list as you type.",
            ephemeral=True)
        return

    category = find_category(removed.category_id)
    name = category['name'] if category else removed.category_id
    await interaction.response.send_message(f"🗑️ Removed **{removed.text}** from **{name}**.",
                                            ephemeral=True, suppress_embeds=True)
