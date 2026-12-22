"""Tests for utils/songs.py: splitting list lines and matching names however they were typed."""

import pytest

from utils.songs import artist_key, find_repeats, split_song, title_key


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


@pytest.mark.parametrize("one, other", [
    ("Mamamoo", "Mamamoo+"), ("Younha", "Youha"), ("NCT 127", "NCT Dream"), ("tripleS", "tripleS ∞")])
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


class TestFindRepeats:
    """find_repeats spots a song a member has listed more than once."""

    @pytest.mark.parametrize("first, second", [
        ("StayC // Young Luv", "StayC // Young Luv"),
        ("IU // Blueming", "iu // blueming!"),                  # capitals and punctuation
        ("RV // Psycho", "Red Velvet // Psycho"),               # an artist's nickname
        ("IU // Eight", "IU // Eight (feat. Suga)"),
        ("X // You & Me", "X // You and Me"),
        ("Just a title", "just a title"),
    ])
    def test_the_same_song(self, first, second):
        assert find_repeats({"A": f"1. Other // Song\n2. {first}", "B": f"1. {second}"}) == [
            (first, ["A #2", "B #1"])]

    @pytest.mark.parametrize("first, second", [
        ("IU // Blueming", "IU // Palette"),
        ("IU // Hello", "Joy // Hello"),
        ("IVE // Eleven", "IVE // Eleven (Eng. Ver.)"),         # another version is its own pick
        ("", ""),                                               # lines that were only a link
    ])
    def test_different_songs(self, first, second):
        assert find_repeats({"A": f"1. {first}\n2. {second}"}) == []

    def test_every_place_is_given(self):
        assert find_repeats({"A": "1. X // Y\n2. P // Q\n3. X // Y", "B": "1. X // Y"}) == [
            ("X // Y", ["A #1", "A #3", "B #1"])]
