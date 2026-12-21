"""
Who the HMA nominees and Top 100 songs so far count for: keeps the spellings of a new list the same as before,
and tells the admin what to check in it.
"""

from collections import defaultdict
from collections.abc import Iterable

from db.top_songs import get_artist_spellings
from utils.nominees import NomineeArtists
from utils.songs import artist_key


class ArtistCredits:
    """The artists credited so far (each with the year it was for), as background for a new list for `year`."""

    def __init__(self, year: int, credited_so_far: Iterable[tuple[int, NomineeArtists]]):
        self.spellings: dict[str, set[str]] = defaultdict(set)
        self.pairs: set[tuple[str, str]] = set()
        self.latest_groups: dict[str, tuple[int, tuple[str, ...]]] = {}
        for credit_year, artists in sorted(credited_so_far, key=lambda credit: credit[0]):
            for name in (*artists.credited, *artists.related):
                self.spellings[artist_key(name)].add(name)
            self.pairs |= {(name, group) for name in artists.credited for group in artists.related}
            # With several artists it isn't clear whose group it is, and a later group says nothing about this year
            if len(artists.credited) == 1 and credit_year <= year:
                self.latest_groups[artists.credited[0]] = (credit_year, artists.related)
        self.lists = get_artist_spellings()

    @property
    def units(self) -> set[str]:
        """Acts with a joint name, such as "Moonbin & Sanha"."""
        return {key for key, names in self.spellings.items() if any(" & " in name or " x " in name for name in names)}

    def _spell(self, name: str, groups: tuple[str, ...] = ()) -> str:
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

    def spelled_as_before(self, artists: NomineeArtists) -> NomineeArtists:
        """The same artists and groups, in the spellings already in use."""
        related = tuple(dict.fromkeys(self._spell(group) for group in artists.related))
        credited = tuple(dict.fromkeys(self._spell(name, related) for name in artists.credited))
        return NomineeArtists(credited, related)

    def notes_on(self, new_list: Iterable[NomineeArtists], first_time: str) -> list[str]:
        """What to check: new artist and group pairs, artists seen for the `first_time`, and groups left out."""
        new_artists, new_pairs, left_out = [], [], []
        for artists in new_list:
            credited, related = artists.credited, artists.related
            new_artists += [name for name in credited if artist_key(name) not in self.spellings]
            for group in related:
                if not any((name, group) in self.pairs for name in credited):
                    new_pairs.append(f"{' & '.join(credited)} → {group}")
            if len(credited) == 1 and not related:
                last_year, groups = self.latest_groups.get(credited[0], (None, ()))
                if groups:
                    left_out.append(f"{credited[0]} ({', '.join(groups)} in {last_year})")

        found = (("🆕 New artist and group", "; ", new_pairs), (f"🆕 {first_time}", ", ", new_artists),
                 ("⚠️ No group given this time", ", ", left_out))
        return [f"{label}: {separator.join(dict.fromkeys(names))}" for label, separator, names in found if names]
