"""Tests for utils/songs.py: splitting list lines and matching names however they were typed."""

import pytest

from utils.songs import artist_key, credited_artists, split_song, title_key


@pytest.mark.parametrize("line, song", [
    ("3. IU // Blueming", ("IU", "Blueming")),
    ("IU // Blueming", ("IU", "Blueming")),
    ("1. 2NE1 // I Am The Best", ("2NE1", "I Am The Best")),
    ("1. IU ft. Suga // Eight", ("IU", "Eight")),
    ("1. IU // Eight (feat. Suga)", ("IU", "Eight")),
    ("1. IU // Eight feat. Suga", ("IU", "Eight")),
    ("1. PSY (prod. & feat. SUGA) // That That", ("PSY", "That That")),
    ("1. ARTMS //  unf/air ", ("ARTMS", "unf/air")),
    ("1. just a title", (None, "just a title")),
])
def test_split_song(line, song):
    assert split_song(line) == song


@pytest.mark.parametrize("one, other", [
    ("StayC", "STAYC"),
    ("(G)I-DLE", "i-dle"),
    ("Rosé", "Rose"),
    ("woo!ah!", "WOOAH"),
    ("Girls’ Generation", "SNSD"),
    ("Sua (Dreamcatcher)", "SUA"),
    ("ZEROBASEONE", "ZB1"),
])
def test_an_artist_is_recognised_however_it_is_typed(one, other):
    assert artist_key(one) == artist_key(other)


@pytest.mark.parametrize("one, other", [("Mamamoo", "Mamamoo+"), ("Younha", "Youha"), ("NCT 127", "NCT Dream")])
def test_different_artists_stay_apart(one, other):
    assert artist_key(one) != artist_key(other)


@pytest.mark.parametrize("one, other", [
    ("Hype Boy", "HYPE  BOY"),
    ("Eleven", "Eleven (Eng. Ver.)"),
    ("Eve, Psyche & The Bluebeard's Wife", "Eve, Psyche, and the Bluebeards wife"),
])
def test_a_title_is_recognised_however_it_is_typed(one, other):
    assert title_key(one) == title_key(other)


@pytest.mark.parametrize("name", ["(Intro)", "!!!", "사랑"])
def test_a_name_of_only_notes_symbols_or_hangul_still_has_a_key(name):
    assert artist_key(name)
    assert title_key(name)


@pytest.mark.parametrize("winner, artists", [
    ("IVE", ["IVE"]),
    ("Itzy - Wannabe", ["Itzy"]),
    ("Yeji (Itzy) - River", ["Yeji"]),
    ("Yena ft. Bibi - Smiley", ["Yena", "Bibi"]),
    ("Key & Taeyeon - Hate That...", ["Key", "Taeyeon"]),
    ("LE SSERAFIM, ILLIT & KATSEYE - ICONIC BY MISTAKE", ["LE SSERAFIM", "ILLIT", "KATSEYE"]),
    ("(G)I-DLE - Wife", ["(G)I-DLE"]),
    ("Gyubin - Hold My Hand (orig. IU)", ["Gyubin"]),
])
def test_credited_artists(winner, artists):
    assert credited_artists(winner) == artists


@pytest.mark.parametrize("winner, unit", [
    ("Irene & Seulgi (Red Velvet)", "Irene & Seulgi"),
    ("Red Velvet - Irene & Seulgi", "Irene & Seulgi"),
    ("tripleS Visionary Vision", "tripleS Visionary Vision"),
])
def test_a_sub_unit_is_credited_as_one_act(winner, unit):
    assert credited_artists(winner, is_sub_unit=True) == [unit]
