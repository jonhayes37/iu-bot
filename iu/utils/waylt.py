"""Pure helpers for "What Are You Listening To?" (WAYLT), the list event that runs every three months."""

import re

_EDITION = re.compile(r"[A-Z][a-z]+ \d{4}")


def is_waylt(event_name: str) -> bool:
    """True if a list event with this name is a What Are You Listening To."""
    return "listening to" in event_name.lower()


def edition(event_name: str) -> str:
    """The "October 2026" in "What Are You Listening To? - October 2026", or the whole name if it has no month."""
    match = _EDITION.search(event_name)
    return match.group() if match else event_name
