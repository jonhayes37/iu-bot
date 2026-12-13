"""Commands related to the in-server heart currency."""
import logging
import random
import re
import discord
from config import Channel
from db.merch import get_user_balance, modify_db_balance, modify_db_balances
from utils.validation import admin_only, validate_channel

logger = logging.getLogger('iu-bot')

NO_MENTIONS = "I couldn't find any valid user mentions. Please make sure to actually @mention the eligible members!"
# Every mention is tagged in the reply (2000 characters at most), and a mention is at least 20 characters
MAX_USERS_TEXT = 1800


def _mentioned_ids(text: str) -> list[int]:
    """The users @mentioned in text (as <@123> or <@!123>), each once, in the order they were given."""
    return [int(uid) for uid in dict.fromkeys(re.findall(r'<@!?(\d+)>', text))]

@discord.app_commands.command(name='check-balance',
              description="Check how many hearts you have available to spend.")
async def check_balance(interaction: discord.Interaction):
    """The Discord command logic for checking a user's wallet."""
    restricted = await validate_channel(interaction, Channel.MERCH_BOOTH)
    if restricted:
        return

    # Fetch the balance
    balance = get_user_balance(interaction.user.id)

    # Format the response
    embed = discord.Embed(
        title="🎫 Your Wallet",
        description=f"You currently have **{balance} heart{'s' if balance != 1 else ''}** available to spend.",
        color=discord.Color(0xFF4980)
    )

    # Add a helpful footer for user navigation
    embed.set_footer(text="Use /view-merch to see what you can buy!")

    # We send this publicly in the channel so others can see!
    await interaction.response.send_message(embed=embed)

@discord.app_commands.command(name='modify-balance',
                              description="[Admin only] Modify the heart balance of one or more users.")
@discord.app_commands.describe(
    users="Mention everyone to change (e.g., @Alice @Bob @Charlie); each gets the same amount",
    amount="The number of hearts to add to each user (use negative to subtract)",
    reason="Why this modification is being made (for the audit log)"
)
@admin_only
async def modify_balance(interaction: discord.Interaction, users: discord.app_commands.Range[str, 1, MAX_USERS_TEXT],
                         amount: int, reason: str):
    """The Discord command logic for modifying balances."""
    restricted = await validate_channel(interaction, Channel.DISPATCH_NEWS)
    if restricted:
        logger.error("Wrong channel for balance modification command, must be #dispatch-news.")
        return

    user_ids = _mentioned_ids(users)
    if not user_ids:
        await interaction.response.send_message(NO_MENTIONS, ephemeral=True)
        return

    # One transaction: everyone's balance changes, or (on an error) nobody's does
    modify_db_balances(interaction.user.id, user_ids, amount, reason)

    # Format the response
    action = "Awarded" if amount >= 0 else "Deducted"
    abs_amount = abs(amount)
    each = " each" if len(user_ids) > 1 else ""
    mentions = [f"<@{uid}>" for uid in user_ids]

    # Send a public embed to the dispatch-news log
    embed = discord.Embed(
        title="Balance Modification",
        description=f"**{len(user_ids)} user{'s' if len(user_ids) != 1 else ''}:** {', '.join(mentions)}",
        color=discord.Color.green() if amount >= 0 else discord.Color.red()
    )
    embed.add_field(name="Amount", value=f"{action} {abs_amount} heart{'s' if abs_amount != 1 else ''}{each}",
                    inline=True)
    embed.add_field(name="Reason", value=reason, inline=True)
    embed.set_footer(text=f"Authorized by {interaction.user.display_name}")

    # Mentions inside an embed don't notify anyone, so everyone is also tagged in the message itself
    await interaction.response.send_message(" ".join(mentions), embed=embed)

@discord.app_commands.command(name='random-award',
              description="[Admin] Picks a random user from a list to win hearts!")
@discord.app_commands.describe(
    users="Mention the users to include (e.g., @Alice @Bob @Charlie)",
    amount="The number of hearts to award the winner",
    reason="What this award is for (e.g., Watch Party Attendee)"
)
@admin_only
async def random_award(interaction: discord.Interaction, users: str, amount: int, reason: str):
    """The Discord command logic for a random giveaway."""

    # Channel restriction check
    restricted = await validate_channel(interaction, Channel.DISPATCH_NEWS)
    if restricted:
        return

    # Each person is one entry however often they were mentioned, listed in the order they were given
    unique_ids = _mentioned_ids(users)
    if not unique_ids:
        await interaction.response.send_message(NO_MENTIONS, ephemeral=True)
        return

    winner_id = random.choice(unique_ids)

    modify_db_balance(interaction.user.id, winner_id, amount, f"Random Award: {reason}")

    # Everyone who could have won is listed (embed mentions don't ping them), so the draw can be checked
    entrants = ", ".join(f"<@{uid}>" for uid in unique_ids)
    embed = discord.Embed(
        title="Random Award Winner!",
        description=f"Drawn from {len(unique_ids)} entrant{'s' if len(unique_ids) != 1 else ''}: {entrants}",
        color=discord.Color.gold()
    )
    embed.add_field(name="Winner", value=f"<@{winner_id}>", inline=False)
    embed.add_field(name="Prize", value=f"**{amount} hearts!**", inline=True)
    embed.add_field(name="Reason", value=reason, inline=True)
    embed.set_footer(text=f"Rolled by {interaction.user.display_name}")

    # Mentions inside an embed don't notify anyone, so the winner is also tagged in the message itself
    await interaction.response.send_message(f"Congratulations <@{winner_id}>!", embed=embed)
