"""Pure helpers for K-Potpourri: reading an event's number, and the order of a playlist."""

import random
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import TypeVar

from config import POTPOURRI_ORDER

EVENT_NAME = "k-potpourri"
_EVENT_NUMBER = re.compile(rf"{EVENT_NAME}\s*#?\s*(\d+)", re.IGNORECASE)

T = TypeVar("T")


def is_potpourri(event_name: str) -> bool:
    """True if a scheduled event with this name is a K-Potpourri."""
    return EVENT_NAME in event_name.lower()


def potpourri_number(event_name: str) -> int | None:
    """The 37 in "K-Potpourri 37: Winter Special", or None if the name has no number."""
    match = _EVENT_NUMBER.search(event_name)
    return int(match.group(1)) if match else None


def not_in_order(user_ids: Iterable[int | None]) -> list[int]:
    """The members who have no fixed place in the playlist order yet, each once, as first seen."""
    return [user_id for user_id in dict.fromkeys(user_ids) if user_id and user_id not in POTPOURRI_ORDER]


def playlist_members(user_ids: Iterable[int]) -> list[int]:
    """These members in the order they take turns: POTPOURRI_ORDER, then anyone else as they were given."""
    given = list(user_ids)
    return [user_id for user_id in POTPOURRI_ORDER if user_id in given] + not_in_order(given)


def round_robin(picks: Mapping[int, Sequence[T]]) -> list[tuple[int, T]]:
    """
    Everyone's picks as one playlist of (user ID, pick): everyone's first, then everyone's second, and so on.
    The order of the members is the same in every round: POTPOURRI_ORDER, then anyone else in an order drawn
    at random here. Someone who runs out of picks drops out of the later rounds.
    """
    members = playlist_members(random.sample(list(picks), len(picks)))
    rounds = max((len(theirs) for theirs in picks.values()), default=0)
    return [(user_id, picks[user_id][turn]) for turn in range(rounds) for user_id in members
            if turn < len(picks[user_id])]
