"""Business logic for role-related commands."""

import logging
import discord
from config import Channel
from db.roles import (
    get_all_roles_grouped, get_display_message_ids, register_new_role,
    replace_display_message_ids
)
from utils.validation import admin_only

logger = logging.getLogger('iu-bot')

# The longest value a suggestion can carry, so a longer category couldn't be suggested
MAX_CATEGORY_LENGTH = 100


def _listed_categories() -> list[str]:
    """The categories shown in #roles (those with at least one role), in the order they're shown."""
    return sorted(get_all_roles_grouped(), key=str.casefold)


def _as_listed(category: str) -> str:
    """The category as #roles already spells it (ignoring case and spaces at either end), or as typed if it's new."""
    category = category.strip()
    listed = _listed_categories()
    if category in listed:
        return category
    return next((name for name in listed if name.casefold() == category.casefold()), category)


async def role_category_autocomplete(_: discord.Interaction, current: str):
    """Suggests the categories in #roles whose name contains what the admin has typed."""
    typed = current.strip().casefold()
    matches = [name for name in _listed_categories() if typed in name.casefold()]
    return [discord.app_commands.Choice(name=name, value=name) for name in matches[:25]]


@discord.app_commands.command(name='register-role',
                              description="[Admin] Add a new assignable role to the #roles channel.")
@discord.app_commands.describe(
    role="The server role members will be able to give themselves",
    category="The heading it's listed under in #roles: pick one, or type a new one to create it",
    aliases="Optional: other names members can type for it, separated by commas"
)
@discord.app_commands.autocomplete(category=role_category_autocomplete)
@admin_only
async def register_role(
    interaction: discord.Interaction,
    role: discord.Role,
    category: discord.app_commands.Range[str, 1, MAX_CATEGORY_LENGTH],
    aliases: str = ""  # Making it optional in the Discord UI
):
    """Parses input, updates the database, and syncs the #roles channel UI."""
    # Defer the response since syncing the channel might take a second
    await interaction.response.defer(ephemeral=True)

    category = _as_listed(category)
    alias_list = [a.strip() for a in aliases.split(',')] if aliases else []
    clashes = register_new_role(role.id, role.name, category, alias_list)
    if clashes:
        taken = "\n".join(f"- `{c.alias}` is already used by **{c.role_name}**" for c in clashes)
        await interaction.followup.send(
            f"❌ Couldn't register **{role.name}**, so nothing was changed. Every name a role answers to "
            f"(including its own name) must be unique:\n{taken}\n"
            "Choose different aliases and run the command again.", ephemeral=True)
        return

    # Trigger a UI sync
    roles_channel = discord.utils.get(interaction.guild.text_channels, name=Channel.ROLES)
    if roles_channel:
        await _sync_roles_display(roles_channel)
        await interaction.followup.send(
            f"Registered **{role.name}** under **{category}** and updated the channel!", ephemeral=True)
    else:
        await interaction.followup.send(
            f"Registered **{role.name}**, but I couldn't find the `#roles` channel to update the display.",
            ephemeral=True)
        logger.error("Roles channel not found during sync attempt.")

@discord.app_commands.command(name='sync-roles', description="[Admin] Sync the roles display in the #roles channel.")
@admin_only
async def sync_roles(
    interaction: discord.Interaction
):
    """Edits, adds, or deletes messages in the #roles channel to match the DB."""
    # Editing the channel's messages is a series of Discord calls, which can outlast the 3 seconds
    # allowed for a first response
    await interaction.response.defer(ephemeral=True)

    roles_channel = discord.utils.get(interaction.guild.text_channels, name=Channel.ROLES)
    if not roles_channel:
        await interaction.followup.send("❌ I couldn't find the `#roles` channel.", ephemeral=True)
        return

    await _sync_roles_display(roles_channel)
    await interaction.followup.send("✅ The `#roles` display is up to date.", ephemeral=True)

async def _sync_roles_display(roles_channel: discord.TextChannel):
    chunks = _build_display_chunks()
    existing_ids = get_display_message_ids()
    new_tracked_ids = []

    for i, chunk in enumerate(chunks):
        if i < len(existing_ids):
            # We have an existing message to edit
            try:
                msg = await roles_channel.fetch_message(existing_ids[i])
                await msg.edit(content=chunk)
                new_tracked_ids.append(msg.id)
            except discord.NotFound:
                # The message was manually deleted, so we create a new one
                new_msg = await roles_channel.send(chunk)
                new_tracked_ids.append(new_msg.id)
        else:
            # We have more chunks than existing messages, so we send new ones
            new_msg = await roles_channel.send(chunk)
            new_tracked_ids.append(new_msg.id)

    if len(existing_ids) > len(chunks):
        for leftover_id in existing_ids[len(chunks):]:
            try:
                msg = await roles_channel.fetch_message(leftover_id)
                await msg.delete()
            except discord.NotFound:
                pass # Already deleted

    replace_display_message_ids(new_tracked_ids)
    logger.info("Successfully synced the #roles display messages.")

def _build_display_chunks() -> list[str]:
    """Builds the formatted strings, chunking them safely under 2000 characters."""
    grouped_data = get_all_roles_grouped()
    chunks = []
    current_chunk = ""

    # Sort categories case-insensitively
    for category in sorted(grouped_data.keys(), key=str.casefold):
        roles = grouped_data[category]
        cat_header = f"**{category}**\n"

        # Start a new chunk if the header pushes us over
        if len(current_chunk) + len(cat_header) > 1900:
            chunks.append(current_chunk.strip())
            current_chunk = ""

        current_chunk += cat_header

        # Sort role names case-insensitively
        for role_name, aliases in sorted(roles.items(), key=lambda item: item[0].casefold()):
            line = f"- `{role_name}`"
            if aliases:
                alias_str = ", ".join(f"`{a}`" for a in aliases)
                line += f" (aliases {alias_str})"
            line += "\n"

            # Start a new chunk if this specific role pushes us over
            if len(current_chunk) + len(line) > 1900:
                chunks.append(current_chunk.strip())
                current_chunk = line
            else:
                current_chunk += line

        current_chunk += "\n" # Spacing between categories

    if current_chunk.strip():
        chunks.append(current_chunk.strip())

    return chunks
