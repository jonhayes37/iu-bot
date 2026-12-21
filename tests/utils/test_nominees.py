"""Tests for utils/nominees.py: who a nominee counts for, from how it's written."""

import pytest

from utils.nominees import parse_nominee


@pytest.mark.parametrize("nominee, credited, related", [
    # A group in brackets after an artist is the related group
    ("Minho (SHINee)", ["Minho"], ["SHINee"]),
    ("Yeji (Itzy) - River", ["Yeji"], ["Itzy"]),
    ("Minnie ((G)I-DLE) - Tomboy", ["Minnie"], ["(G)I-DLE"]),
    ("Taeyong (NCT 127, NCT) - Ay-yo", ["Taeyong"], ["NCT 127", "NCT"]),
    ("Goeun & Yuki (Purple Kiss) - On My Way", ["Goeun", "Yuki"], ["Purple Kiss"]),
    ("Moonbin (Astro) & Moon Sua (Billlie) - Candy In My Ear", ["Moonbin", "Moon Sua"], ["Astro", "Billlie"]),
    ("Seoho (ONEUS), Sungkook (VANNER) - Golden", ["Seoho", "Sungkook"], ["ONEUS", "VANNER"]),
    # Without brackets there is no related group
    ("Minho", ["Minho"], []),
    ("IVE - HEYA", ["IVE"], []),
    ("NMIXX Lily - POV", ["NMIXX Lily"], []),
    # Brackets in a name or a title aren't a group
    ("(G)I-DLE - Wife", ["(G)I-DLE"], []),
    ("Soyeon & (G)I-DLE - Song", ["Soyeon", "(G)I-DLE"], []),
    ("ALL(H)OURS - Gimme Gimme", ["ALL(H)OURS"], []),
    ("LOONA - PTT (Paint The Town)", ["LOONA"], []),
    ("Kep1er - Maniac (orig. Stray Kids)", ["Kep1er"], []),
    ("Act (unclosed - Song", ["Act (unclosed"], []),
    # Collaborations
    ("Yena ft. Bibi - Smiley", ["Yena", "Bibi"], []),
    ("LE SSERAFIM, ILLIT & KATSEYE - ICONIC BY MISTAKE", ["LE SSERAFIM", "ILLIT", "KATSEYE"], []),
    ("TWS x 24KGOLDN - You Like It I Love It", ["TWS", "24KGOLDN"], []),
    ("Tomorrow X Together - Deja Vu", ["Tomorrow X Together"], []),
    ("izna+Hearts2Hearts - As If It's Your Last", ["izna", "Hearts2Hearts"], []),
    ("Mamamoo+ - Chico Malo", ["Mamamoo+"], []),
    ("aespa - WDA (feat. G-DRAGON)", ["aespa", "G-DRAGON"], []),
    ("aespa - WDA feat. G-DRAGON", ["aespa", "G-DRAGON"], []),
    ("Junhee (feat. Wow) - Get Out", ["Junhee", "Wow"], []),
])
def test_who_a_nominee_counts_for(nominee, credited, related):
    artists = parse_nominee(nominee, "best_collab")

    assert (list(artists.credited), list(artists.related)) == (credited, related)


def test_an_act_with_a_joint_name_stays_whole():
    artists = parse_nominee("Moonbin & Sanha (Astro) - Madness", "soty", units={"moonbinsanha"})

    assert (artists.credited, artists.related) == (("Moonbin & Sanha",), ("Astro",))


@pytest.mark.parametrize("nominee, unit, group", [
    ("Irene & Seulgi (Red Velvet)", "Irene & Seulgi", ("Red Velvet",)),
    ("Red Velvet - Irene & Seulgi", "Irene & Seulgi", ("Red Velvet",)),
    ("Misamo", "Misamo", ()),
])
def test_a_sub_unit_is_one_act(nominee, unit, group):
    artists = parse_nominee(nominee, "best_subunit")

    assert (artists.credited, artists.related) == ((unit,), group)


def test_a_comma_before_the_last_artist_is_not_part_of_their_name():
    assert parse_nominee("Daesung, G-Dragon, & Taeyang - Home Sweet Home", "best_collab").credited == (
        "Daesung", "G-Dragon", "Taeyang")
