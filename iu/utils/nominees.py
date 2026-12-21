"""
Who an HMA nominee counts for, read from how the admin writes it in /hma-set-nominees.

- **Credited**: every artist named before " - ", separated by "&", ",", "ft.", "feat.", " x " or "+", and a
  guest in the title, "(feat. X)".
- **Related**: the group in brackets straight after an artist: "Minho (SHINee)", "Yeji (Itzy) - River",
  "Taeyong (NCT 127, NCT) - Ay-yo". Nothing is guessed: no brackets, no related group.

Brackets in the title are part of the title ("PTT (Paint The Town)", "Maniac (orig. Stray Kids)"), and so
are brackets that are part of a name ("(G)I-DLE", "ALL(H)OURS").
"""

import re
from collections.abc import Collection
from dataclasses import dataclass

from utils.songs import artist_key

SUB_UNIT_CATEGORY = "best_subunit"

# Only a small x separates artists: Tomorrow X Together is one group
_SEPARATORS = re.compile(r"\s+(?i:ft|feat)\.?\s+|\s+&\s+|,\s+|\s+x\s+|\+(?=\S)")
_GUEST_NOTE = re.compile(r"^(?:ft|feat)\.?\s+(?P<guests>.+)$", re.IGNORECASE)
_TITLE_GUESTS = re.compile(r"[(\[](?:ft|feat)\.?\s+(?P<guests>[^)\]]+)[)\]]|\s(?:ft|feat)\.?\s+(?P<rest>.+)$",
                           re.IGNORECASE)


@dataclass(frozen=True)
class NomineeArtists:
    """The artists a nominee names, and the groups they are nominated as members (or a sub-unit) of."""
    credited: tuple[str, ...]
    related: tuple[str, ...] = ()


def _brackets(text: str) -> list[tuple[int, int]]:
    """Where each "(...)" that follows a space and ends a name starts and ends. Brackets inside them are included."""
    found, position = [], 0
    while (start := text.find(" (", position)) != -1:
        depth, end = 0, start + 1
        while end < len(text):
            depth += {"(": 1, ")": -1}.get(text[end], 0)
            end += 1
            if depth == 0:
                break
        ends_a_name = depth == 0 and (end == len(text) or text[end] in " ,")
        if ends_a_name:
            found.append((start, end))
        position = end if ends_a_name else start + 2
    return found


def _split_act(nominee: str) -> tuple[str, str]:
    """("Yeji (Itzy)", "River") for "Yeji (Itzy) - River". The title is empty for a nominee that is just an artist."""
    act, _, title = nominee.partition(" - ")
    return act.strip(), title.strip()


def _names(text: str, units: Collection[str]) -> list[str]:
    """The artists in "A & B ft. C". An act known by a joint name ("Moonbin & Sanha") stays whole."""
    if artist_key(text) in units:
        return [text]
    return [name.strip() for name in _SEPARATORS.split(text) if name.strip()]


def parse_nominee(nominee: str, category_id: str, units: Collection[str] = ()) -> NomineeArtists:
    """Who the nominee counts for. `units` are the keys (utils/songs.artist_key) of acts with a joint name."""
    act, title = _split_act(" ".join(nominee.split()))
    guests, related = [], []
    for start, end in reversed(_brackets(act)):
        note = act[start + 2:end - 1].strip()
        act = act[:start] + act[end:]
        guest = _GUEST_NOTE.match(note)
        if guest:
            guests = _names(guest["guests"], units) + guests
        else:
            related = [group.strip() for group in note.split(",") if group.strip()] + related

    if category_id == SUB_UNIT_CATEGORY:
        # One act, whatever its name looks like. "Red Velvet - Irene & Seulgi" names the group first.
        credited = [title or act]
        related += [act] if title else []
    else:
        credited = _names(act, units)
        for match in _TITLE_GUESTS.finditer(title):
            guests += _names((match["guests"] or match["rest"]).strip(), units)
    return NomineeArtists(tuple(dict.fromkeys(credited + guests)), tuple(dict.fromkeys(related)))
