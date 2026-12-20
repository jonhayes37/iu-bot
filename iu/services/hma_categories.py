"""
The active HMA categories, kept in memory so the category suggestions shown as people type never wait on
the database. They're loaded at startup (or on first use) and read again after an admin adds or removes one.
"""

from db.hmas import get_active_hma_categories


class _CategoryCache:
    """Holds the active categories once read (rows as get_active_hma_categories gives them)."""

    def __init__(self):
        self.categories: list[dict] | None = None

    def get(self) -> list[dict]:
        if self.categories is None:
            self.categories = get_active_hma_categories()
        return self.categories


_cache = _CategoryCache()


def load_categories() -> None:
    """Reads the active categories from the database now (at startup), replacing any held."""
    _cache.categories = get_active_hma_categories()


def forget_categories() -> None:
    """Drops the held categories after a change, so the next use reads them again."""
    _cache.categories = None


def active_categories() -> list[dict]:
    """The active categories (category_id, name and family), Daesangs first, then Bonsangs, then Fun awards."""
    return _cache.get()


def matching_categories(typed: str) -> list[dict]:
    """The active categories whose ID or name contains what was typed, ignoring case."""
    typed = typed.casefold()
    return [c for c in active_categories() if typed in c['category_id'].casefold() or typed in c['name'].casefold()]


def find_category(value: str) -> dict | None:
    """The active category with that ID, or failing that that name (ignoring case and spaces at either end)."""
    value = value.strip()
    by_name = None
    for category in active_categories():
        if category['category_id'] == value:
            return category
        if by_name is None and category['name'].casefold() == value.casefold():
            by_name = category
    return by_name
