"""String-related helper functions"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from db.listen_game import Standing

def get_ordinal(n: int) -> str:
    """Returns the ordinal string for a number (e.g., 1 -> 1st, 2 -> 2nd)."""
    if 11 <= (n % 100) <= 13:
        return f"{n}th"
    return f"{n}{['th', 'st', 'nd', 'rd', 'th', 'th', 'th', 'th', 'th', 'th'][n % 10]}"

def split_message(text: str, limit: int = 2000) -> list[str]:
    """Splits text between lines into messages of at most `limit` characters (Discord's maximum by default)."""
    messages = [""]
    for line in text.split("\n"):
        longer = f"{messages[-1]}\n{line}" if messages[-1] else line
        if len(longer) <= limit:
            messages[-1] = longer
        else:
            messages.append(line)
    return messages

def generate_leaderboard_text(leaderboard: list["Standing"]) -> str:
    """Formats the leaderboard data into a clean Discord message string."""
    board_text = "🏆 **Listen Game - Final Leaderboard** 🏆\n"
    board_text += "Thank you all for playing! Here are the final standings:\n\n"

    for i, player in enumerate(leaderboard, start=1):
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else ""
        board_text += f"{medal} **{get_ordinal(i)}:** <@{player.user_id}> — {player.score} pts\n"

    return board_text
