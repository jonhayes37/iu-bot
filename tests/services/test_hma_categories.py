"""Tests for services/hma_categories.py: the active HMA categories kept in memory for suggestions."""

import pytest

from config import Database
from db.hmas import add_category, get_active_hma_categories, remove_category
from services import hma_categories
from services.hma_categories import (
    active_categories, find_category, forget_categories, load_categories, matching_categories
)


@pytest.fixture(autouse=True)
def _hmas_database(databases):
    databases(Database.HMAS)


@pytest.fixture(name="database_reads")
def _database_reads(monkeypatch):
    """Counts the times the categories are read from the database."""
    reads = []

    def counted():
        reads.append(1)
        return get_active_hma_categories()

    monkeypatch.setattr(hma_categories, "get_active_hma_categories", counted)
    return reads


class TestHolding:
    """The categories are read once and held until a change."""

    def test_they_are_the_active_categories_in_the_forms_order(self):
        assert active_categories() == get_active_hma_categories()

    def test_they_are_read_on_first_use_and_then_held(self, database_reads):
        active_categories()
        active_categories()
        matching_categories("song")
        find_category("soty")

        assert len(database_reads) == 1

    def test_loading_at_startup_means_using_them_reads_nothing(self, database_reads):
        load_categories()
        active_categories()

        assert len(database_reads) == 1

    def test_a_change_shows_up_after_they_are_forgotten(self):
        load_categories()
        remove_category("soty")
        add_category("best_fancam", "fun", "Best Fancam")

        assert find_category("soty") is not None            # still the held list

        forget_categories()

        assert find_category("soty") is None
        assert find_category("best_fancam")["name"] == "Best Fancam"

    def test_loading_again_reads_the_database_again(self):
        load_categories()
        remove_category("soty")

        load_categories()

        assert find_category("soty") is None


class TestMatching:
    """matching_categories finds what someone is typing, by name or ID."""

    def test_by_name_or_id_ignoring_case(self):
        assert [c["category_id"] for c in matching_categories("song OF")] == ["soty"]
        assert [c["category_id"] for c in matching_categories("SOTY")] == ["soty"]

    def test_nothing_typed_matches_them_all(self):
        assert matching_categories("") == active_categories()

    def test_no_match(self):
        assert matching_categories("zzz") == []


class TestFinding:
    """find_category accepts a category's ID, or its name as typed."""

    def test_by_id(self):
        assert find_category("soty")["name"] == "Song of the Year"

    def test_by_name_ignoring_case_and_spaces(self):
        assert find_category("  song of the YEAR ")["category_id"] == "soty"

    def test_an_id_wins_over_another_categorys_name(self):
        add_category("misc", "fun", "soty")

        assert find_category("soty")["name"] == "Song of the Year"

    @pytest.mark.parametrize("value", ["nope", "song", ""])
    def test_anything_else_is_not_a_category(self, value):
        assert find_category(value) is None

    def test_a_removed_category_is_not_found(self):
        remove_category("best_band")

        assert find_category("best_band") is None
        assert find_category("Best Band") is None
