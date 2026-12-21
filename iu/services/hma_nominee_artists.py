"""Works out who each HMA nominee counts for, in the spellings used before, and what the admin should check."""

from collections import defaultdict
from dataclasses import dataclass

from db.hmas import NomineeCredit, get_nominee_credits
from db.top_songs import get_artist_spellings
from utils.nominees import NomineeArtists, parse_nominee
from utils.songs import artist_key


@dataclass(frozen=True)
class ReadNominees:
    """Who each nominee counts for, in the order given, and notes about anything seen for the first time."""
    artists: dict[str, NomineeArtists]
    notes: list[str]


class _History:
    """The artists of every nominee so far, apart from the list being replaced."""

    def __init__(self, credits_so_far: list[NomineeCredit], year: int, category_id: str):
        nominees: dict[tuple[int, str, str], NomineeArtists] = {
            (credit.award_year, credit.category_id, credit.nominee): credit.artists for credit in credits_so_far
            if (credit.award_year, credit.category_id) != (year, category_id)}
        self.spellings: dict[str, set[str]] = defaultdict(set)
        self.pairs: set[tuple[str, str]] = set()
        self.latest_groups: dict[str, tuple[int, tuple[str, ...]]] = {}
        for (award_year, _, _), artists in sorted(nominees.items()):
            for name in (*artists.credited, *artists.related):
                self.spellings[artist_key(name)].add(name)
            self.pairs |= {(name, group) for name in artists.credited for group in artists.related}
            if len(artists.credited) == 1:      # otherwise it isn't clear whose group it is
                self.latest_groups[artists.credited[0]] = (award_year, artists.related)
        self.lists = get_artist_spellings()

    @property
    def units(self) -> set[str]:
        """Acts with a joint name, such as "Moonbin & Sanha"."""
        return {key for key, names in self.spellings.items() if any(" & " in name or " x " in name for name in names)}

    def is_known(self, name: str) -> bool:
        return artist_key(name) in self.spellings

    def spell(self, name: str, groups: tuple[str, ...] = ()) -> str:
        """The spelling already in use. People who share a name are told apart by group: "Chaewon (April)"."""
        known = self.spellings.get(artist_key(name), set())
        with_group = {f"{name} ({group})".casefold() for group in groups}
        for candidate in sorted(known):
            if candidate.casefold() in with_group:
                return candidate
        # "Nana (WOOAH)" is only for that Nana: another one keeps the name as written
        untagged = [candidate for candidate in known if not candidate.endswith(")")]
        if len(untagged) == 1:
            return untagged[0]
        return name if known else self.lists.get(artist_key(name), name)


def read_nominees(year: int, category_id: str, nominees: list[str]) -> ReadNominees:
    """Who each nominee counts for, with a note for every new artist, new group, and group left out this time."""
    history = _History(get_nominee_credits(), year, category_id)
    artists, new_artists, new_pairs, left_out = {}, [], [], []
    for nominee in nominees:
        parsed = parse_nominee(nominee, category_id, history.units)
        related = tuple(dict.fromkeys(history.spell(group) for group in parsed.related))
        credited = tuple(dict.fromkeys(history.spell(name, related) for name in parsed.credited))
        artists[nominee] = NomineeArtists(credited, related)

        new_artists += [name for name in credited if not history.is_known(name)]
        for group in related:
            if not any((name, group) in history.pairs for name in credited):
                new_pairs.append(f"{' & '.join(credited)} → {group}")
        if len(credited) == 1 and not related:
            last_year, groups = history.latest_groups.get(credited[0], (None, ()))
            if groups:
                left_out.append(f"{credited[0]} ({', '.join(groups)} in {last_year})")

    notes = []
    if new_pairs:
        notes.append(f"🆕 New artist and group: {'; '.join(dict.fromkeys(new_pairs))}")
    if new_artists:
        notes.append(f"🆕 First nomination: {', '.join(dict.fromkeys(new_artists))}")
    if left_out:
        notes.append(f"⚠️ No group given this time: {', '.join(dict.fromkeys(left_out))}")
    return ReadNominees(artists, notes)
