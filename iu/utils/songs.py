"""Splitting the lines of a list into artist and title, and recognising the same name however it was typed."""
import re
import unicodedata

# Artists the community calls by more than one name, or often misspells: match key -> the key it counts as.
# (stats/common/normalize.py has the same idea for the reports; the bot can't import that package.)
ARTIST_ALIASES = {
    "a20lite": "a2olite",
    "a20soul": "a2osoul",
    "asepa": "aespa",
    "billie": "billlie",
    "booseoksoon": "bss",
    "gidle": "idle",
    "h2h": "hearts2hearts",
    "huntrix": "huntrx",
    "jeonghanxjoshua": "jeonghanjoshua",
    "jeonsoyeon": "soyeon",
    "jypark": "jyp",
    "kiikii": "kiiikiii",
    "kiof": "kissoflife",
    "kirras": "kiiras",
    "kwaneunbi": "kwoneunbi",
    "lsrfm": "lesserafim",
    "lsrm": "lesserafim",
    "lundi": "lunedi",
    "nwjns": "newjeans",
    "rv": "redvelvet",
    "skz": "straykids",
    "snsd": "girlsgeneration",
    "straykidz": "straykids",
    "svt": "seventeen",
    "tommorowxtogether": "txt",
    "tomorrowxtogether": "txt",
    "zerobaseone": "zb1",
}

_LIST_MARKER = re.compile(r"^\d+\.\s*")
_SEPARATOR = " // "
# A guest credit, bracketed or up to the end: "Eight (feat. Suga)", "IU ft. Suga"
_FEATURING = re.compile(r"\s*[(\[]\s*(?:feat|ft|prod|with)\b[^)\]]*[)\]]|\s+(?:feat|ft)\b\.?\s.*$", re.IGNORECASE)
# A bracketed note that ends a word: "Eleven (Eng. Ver.)", but not "(G)I-DLE" or "ALL(H)OURS"
_NOTE = re.compile(r"\s*[(\[][^)\]]*[)\]](?=\s|$)")


def split_song(line: str) -> tuple[str | None, str]:
    """
    (artist, title) for one line of a cleaned list ("3. IU // Blueming"), without guest credits. The artist
    is None when the line has no separator, which the lists accept.
    """
    text = " ".join(_LIST_MARKER.sub("", line).split())
    artist, separator, title = text.partition(_SEPARATOR)
    if not separator:
        return None, text
    return without_guests(artist), without_guests(title)


def without_guests(name: str) -> str:
    """The name without a "feat." credit (unless that's all there is)."""
    return _FEATURING.sub("", name).strip() or name


def _key(text: str) -> str:
    """
    Lowercase letters and digits only: no accents, spaces or punctuation, but Mamamoo+ isn't Mamamoo and
    tripleS ∞ isn't tripleS.
    """
    decomposed = unicodedata.normalize("NFKD", text.replace("+", "plus").replace("∞", "infinity"))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[\W_]+", "", plain.casefold())


def artist_key(artist: str) -> str:
    """The same for every spelling of an artist: case, accents, punctuation, bracketed notes, nicknames."""
    key = _key(_NOTE.sub("", without_guests(artist))) or _key(artist) or artist
    return ARTIST_ALIASES.get(key, key)


def title_key(title: str) -> str:
    """The same for every spelling of a song title. Bracketed notes such as "(Eng. Ver.)" are ignored."""
    title = without_guests(title).replace("&", " and ")
    return _key(_NOTE.sub("", title)) or _key(title) or title


def find_repeats(lists: dict[str, str]) -> list[tuple[str, list[str]]]:
    """
    The songs that appear more than once across a member's cleaned lists, given by name:
    each song as first typed, and its places ("Top 25 #4"). Capitals, punctuation, guest credits and artist
    nicknames don't matter, but a bracketed note does: "Eleven (Eng. Ver.)" is a different pick from "Eleven".
    """
    songs: dict[tuple[str, str], tuple[str, list[str]]] = {}
    for list_name, text in lists.items():
        for position, line in enumerate(text.splitlines(), start=1):
            artist, title = split_song(line)
            if not title:           # a line that was only a link
                continue
            key = (artist_key(artist) if artist else "", _key(title.replace("&", " and ")) or title)
            _, places = songs.setdefault(key, (_LIST_MARKER.sub("", line), []))
            places.append(f"{list_name} #{position}")
    return [(song, places) for song, places in songs.values() if len(places) > 1]
