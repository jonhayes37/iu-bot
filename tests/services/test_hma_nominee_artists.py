"""Tests for services/hma_nominee_artists.py: consistent spellings, and what the admin is told to check."""

import pytest

from config import Database
from db.hmas import set_final_nominees
from db.top_songs import save_top_songs
from services.hma_nominee_artists import read_nominees
from utils.nominees import NomineeArtists


@pytest.fixture(autouse=True)
def _databases(databases):
    databases(Database.HMAS, Database.TOP_SONGS)


def _earlier(nominee, credited, related=(), year=2025, category="soty"):
    set_final_nominees(year, category, [nominee], {nominee: NomineeArtists(tuple(credited), tuple(related))})


def _read(*nominees, category="best_m_solo"):
    return read_nominees(2026, category, list(nominees))


def test_everything_is_new_the_first_time():
    read = _read("Minho (SHINee)", "IVE")

    assert read.artists == {"Minho (SHINee)": NomineeArtists(("Minho",), ("SHINee",)), "IVE": NomineeArtists(("IVE",))}
    assert read.notes == ["🆕 New artist and group: Minho → SHINee", "🆕 First nomination: Minho, IVE"]


def test_nothing_to_say_about_a_group_seen_before():
    _earlier("Minho (SHINee)", ["Minho"], ["SHINee"])

    assert not _read("Minho (SHINee)").notes


def test_a_group_left_out_this_time_is_pointed_out_but_not_added():
    _earlier("Minho (SHINee)", ["Minho"], ["SHINee"])

    read = _read("Minho")

    assert read.artists["Minho"] == NomineeArtists(("Minho",))
    assert read.notes == ["⚠️ No group given this time: Minho (SHINee in 2025)"]


def test_a_known_artist_in_a_new_group_is_pointed_out():
    _earlier("Ten (WayV)", ["Ten"], ["WayV"])

    assert _read("Ten (NCT)").notes == ["🆕 New artist and group: Ten → NCT"]


def test_names_are_spelled_as_in_earlier_nominees_then_as_in_the_lists():
    _earlier("StayC - Bebe", ["StayC"])
    save_top_songs(2025, 1, "jo", "", "1. Le Sserafim // Hot", "", "", "", "")

    read = _read("STAYC - BEBE", "LE SSERAFIM - HOT")

    assert [artists.credited for artists in read.artists.values()] == [("StayC",), ("Le Sserafim",)]


def test_people_who_share_a_name_are_told_apart_by_group():
    _earlier("Chaewon (April) - Celebrity", ["Chaewon (April)"], ["April"], category="soty")
    _earlier("Chaewon (Le Sserafim)", ["Chaewon (Le Sserafim)"], ["Le Sserafim"], category="aoty")

    read = _read("Chaewon (Le Sserafim) - Hot", "Chaewon - Hot")

    assert [artists.credited for artists in read.artists.values()] == [("Chaewon (Le Sserafim)",), ("Chaewon",)]


def test_somebody_new_with_the_same_name_is_not_mistaken_for_the_first():
    _earlier("Nana (WOOAH) - Timing", ["Nana (WOOAH)"], ["WOOAH"])

    read = _read("Nana (After School)")

    assert read.artists["Nana (After School)"] == NomineeArtists(("Nana",), ("After School",))
    assert read.notes[0] == "🆕 New artist and group: Nana → After School"


def test_a_joint_name_used_before_stays_whole():
    _earlier("Moonbin & Sanha (Astro)", ["Moonbin & Sanha"], ["Astro"])

    assert _read("Moonbin & Sanha (Astro) - Madness").artists == {
        "Moonbin & Sanha (Astro) - Madness": NomineeArtists(("Moonbin & Sanha",), ("Astro",))}


def test_the_list_being_replaced_does_not_count_as_earlier():
    _earlier("Minho (SHINee)", ["Minho"], ["SHINee"], year=2026, category="best_m_solo")

    assert _read("Minho (SHINee)").notes[0] == "🆕 New artist and group: Minho → SHINee"
