"""Commands for hosting a trivia night: loading a game, starting it, and fixing things while it runs."""

import discord
from discord import app_commands

from db.trivia import (
    GameStatus, SaveGameResult, StartResult, adjust_score, get_games, get_playing_game, get_snapshot, save_game,
    set_host, skip_clues, start_game, undo_start
)
from ui.results import refuse
from ui.trivia import finish, lobby_view, show_board, show_everything, show_panel
from ui.trivia_board import preview_image
from ui.trivia_text import lobby_embed
from utils.trivia import GameFile, GameFileError, read_game_file
from utils.validation import admin_only

MAX_FILE_SIZE = 200_000         # bytes; a full game is about 10,000
MAX_PROBLEMS_SHOWN = 10
MAX_SUGGESTIONS = 25
MAX_ADJUSTMENT = 10_000
MAX_CLUES_LEFT = 29              # a full board has 30
NO_GAME = "No trivia game is being played."
DMS_CLOSED = ("❌ I couldn't DM you the host panel. Allow direct messages from this server (right-click the server, "
              "Privacy Settings), then run `/trivia-panel`.")


@app_commands.command(name='trivia-upload', description="[Admin] Load a trivia game from a file.")
@app_commands.describe(file="A text file with the whole game")
@admin_only
async def trivia_upload(interaction: discord.Interaction, file: discord.Attachment):
    if file.size > MAX_FILE_SIZE:
        await refuse(interaction, "That file is too big to be a trivia game.")
        return

    await interaction.response.defer(ephemeral=True)
    try:
        game = read_game_file((await file.read()).decode("utf-8-sig"))
    except UnicodeDecodeError:
        await interaction.followup.send("❌ That isn't a text file. Save it as plain text (UTF-8) and try again.")
        return
    except GameFileError as ex:
        shown = "\n".join(f"• {problem[:150]}" for problem in ex.problems[:MAX_PROBLEMS_SHOWN])
        more = len(ex.problems) - MAX_PROBLEMS_SHOWN
        await interaction.followup.send(f"❌ Nothing was saved. Fix these and upload it again:\n{shown}"
                                        + (f"\n…and {more} more." if more > 0 else ""))
        return

    result = save_game(game)
    if result is SaveGameResult.ALREADY_PLAYED:
        await interaction.followup.send(f"❌ **{game.title}** has already been started, so it can't be replaced. "
                                        "Give this one another title.")
        return
    images = [await preview_image(game.clues, round_number) for round_number in (1, 2)]
    await interaction.followup.send(
        _upload_summary(game, result is SaveGameResult.REPLACED),
        files=[discord.File(image, filename=f"round_{number}.png") for number, image in enumerate(images, 1) if image])


def _upload_summary(game: GameFile, replaced: bool) -> str:
    """What was loaded, for the host to check."""
    doubles = [f"{clue.category} for {clue.value} (round {clue.round})" for clue in game.clues if clue.is_daily_double]
    media = sum(clue.media is not None for clue in game.clues)
    lines = [f"✅ **{game.title}** is loaded{', instead of the one uploaded before' if replaced else ''}: "
             f"{len(game.clues)} clues, {media} with a media note.",
             f"⭐ Daily Doubles: {', '.join(doubles)}",
             f"🏁 Final: {game.clues[-1].category}",
             "Run `/trivia-start` in the event's thread when it's time."]
    return "\n".join(lines)


async def _ready_autocomplete(_: discord.Interaction, current: str):
    """Suggests the uploaded games that haven't been played, newest first."""
    return [app_commands.Choice(name=game.title, value=game.game_id) for game in get_games(GameStatus.READY)
            if current.casefold() in game.title.casefold()][:MAX_SUGGESTIONS]


@app_commands.command(name='trivia-start',
                      description="[Admin] Open a trivia game for players to join. Run it in the event's thread.")
@app_commands.describe(game="The uploaded game (start typing its title)")
@app_commands.autocomplete(game=_ready_autocomplete)
@admin_only
async def trivia_start(interaction: discord.Interaction, game: int):
    result = start_game(game, interaction.user.id, interaction.channel.id)
    if result is StartResult.ANOTHER_IS_PLAYING:
        await refuse(interaction, f"**{get_playing_game().title}** is still being played. End it with `/trivia-end`.")
        return
    if result is StartResult.NOT_READY:
        await refuse(interaction, "Pick one of the suggested games. Load a new one with `/trivia-upload`.")
        return

    # The posts and the DM are several Discord calls
    await interaction.response.defer(ephemeral=True)
    try:
        await interaction.channel.send(embed=lobby_embed(get_snapshot(game).game.title, []), view=lobby_view(game))
    except discord.HTTPException:
        undo_start(game)
        raise
    await _send_panel(interaction, game, "✅ Players can join now. Your host panel is in your DMs.")


async def _send_panel(interaction: discord.Interaction, game_id: int, done: str):
    """Sends the host a panel, or explains how to allow the DM."""
    try:
        await show_everything(interaction.client, game_id)
    except discord.Forbidden:
        await interaction.followup.send(DMS_CLOSED, ephemeral=True)
        return
    await interaction.followup.send(done, ephemeral=True)


@app_commands.command(name='trivia-panel',
                      description="[Admin] Get a new host panel and redraw the trivia game being played.")
@admin_only
async def trivia_panel(interaction: discord.Interaction):
    game = get_playing_game()
    if game is None:
        await refuse(interaction, NO_GAME)
        return
    await interaction.response.defer(ephemeral=True)
    set_host(game.game_id, interaction.user.id)
    await _send_panel(interaction, game.game_id, "✅ A new host panel is in your DMs.")


@app_commands.command(name='trivia-adjust-score', description="[Admin] Add or remove points for a trivia player.")
@app_commands.describe(player="Who to change", points="How many points to add (negative to take away)")
@admin_only
async def trivia_adjust_score(interaction: discord.Interaction, player: discord.Member,
                              points: app_commands.Range[int, -MAX_ADJUSTMENT, MAX_ADJUSTMENT]):
    game = get_playing_game()
    if game is None:
        await refuse(interaction, NO_GAME)
        return
    if not adjust_score(game.game_id, player.id, points):
        await refuse(interaction, f"{player.display_name} isn't playing.")
        return
    await interaction.response.defer(ephemeral=True)
    snapshot = get_snapshot(game.game_id)
    await interaction.followup.send(f"✅ {player.display_name} now has **{snapshot.score(player.id)}** ({points:+}).",
                                    ephemeral=True)
    await show_panel(interaction.client, game.game_id)
    if game.picker_id is not None:
        await show_board(interaction.client, game.game_id)


@app_commands.command(name='trivia-skip-ahead',
                      description="[Admin] Skip clues on the current trivia board.")
@app_commands.describe(clues_left="How many to leave, highest values last (0 goes straight to the next round)")
@admin_only
async def trivia_skip_ahead(interaction: discord.Interaction, clues_left: app_commands.Range[int, 0, MAX_CLUES_LEFT]):
    game = get_playing_game()
    if game is None:
        await refuse(interaction, NO_GAME)
        return
    skipped = skip_clues(game.game_id, clues_left)
    if skipped is None:
        await refuse(interaction, "You can skip clues on the two boards, between clues. "
                                  "Start the game or finish the current clue first.")
        return
    if not skipped:
        await refuse(interaction, f"There is nothing to skip: {clues_left} or fewer clues are left on this board.")
        return
    await interaction.response.defer(ephemeral=True)
    await interaction.followup.send(f"✅ Skipped {skipped} clue{'s' if skipped > 1 else ''}.", ephemeral=True)
    await show_panel(interaction.client, game.game_id)
    await show_board(interaction.client, game.game_id, repost=True)


@app_commands.command(name='trivia-end', description="[Admin] End the trivia game with the scores as they are.")
@app_commands.describe(award_hearts="Whether everyone earns hearts for their place")
@admin_only
async def trivia_end(interaction: discord.Interaction, award_hearts: bool):
    game = get_playing_game()
    if game is None:
        await refuse(interaction, NO_GAME)
        return
    await interaction.response.defer(ephemeral=True)
    await finish(interaction.client, game.game_id, award_hearts)
    await interaction.followup.send(f"✅ **{game.title}** is over.", ephemeral=True)
