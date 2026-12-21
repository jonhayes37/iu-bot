"""Works out who each HMA nominee counts for, in the spellings used before, and what the admin should check."""

from dataclasses import dataclass

from db.hmas import get_nominee_credits
from services.artist_credits import ArtistCredits
from utils.nominees import NomineeArtists, parse_nominee


@dataclass(frozen=True)
class ReadNominees:
    """Who each nominee counts for, in the order given, and notes about anything seen for the first time."""
    artists: dict[str, NomineeArtists]
    notes: list[str]


def read_nominees(year: int, category_id: str, nominees: list[str]) -> ReadNominees:
    """Who each nominee counts for, with a note for every new artist, new group, and group left out this time."""
    # The list being replaced doesn't count as an earlier one
    earlier = ArtistCredits(year, [(credit.award_year, credit.artists) for credit in get_nominee_credits()
                                   if (credit.award_year, credit.category_id) != (year, category_id)])
    artists = {nominee: earlier.spelled_as_before(parse_nominee(nominee, category_id, earlier.units))
               for nominee in nominees}
    return ReadNominees(artists, earlier.notes_on(artists.values(), first_time="First nomination"))
