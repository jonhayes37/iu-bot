"""Tests for utils/waylt.py."""

import pytest

from utils.waylt import edition, is_waylt


@pytest.mark.parametrize("name, expected", [
    ("What Are You Listening To? - October 2026", True),
    ("WHAT ARE YOU LISTENING TO", True),
    ("Top 15 K-Pop Songs of 2026 (So Far)", False),
    ("Hidden Theme", False),
])
def test_a_waylt_is_recognised_by_its_name(name, expected):
    assert is_waylt(name) is expected


@pytest.mark.parametrize("name, expected", [
    ("What Are You Listening To? - October 2026", "October 2026"),
    ("What Are You Listening To? - April 2026 Edition", "April 2026"),
    ("What Are You Listening To? - Holiday Special", "What Are You Listening To? - Holiday Special"),
])
def test_an_edition_is_called_by_its_month(name, expected):
    assert edition(name) == expected
