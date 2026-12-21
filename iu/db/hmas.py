"""Database logic for the HMA nomination command.

Every function about one year's awards takes that awards year (the year of the hub or command that asked).
"""
import enum
from dataclasses import dataclass

from config import Database
from db.connection import db_connection
from utils.nominees import NomineeArtists

# A Discord select menu holds at most 25 options, and each family is one menu on the nomination form
MAX_CATEGORIES_PER_FAMILY = 25


class AddCategoryResult(enum.Enum):
    """What add_category did."""
    ADDED = "added"
    RESTORED = "restored"               # a removed category with that ID is back, with the new name and family
    ALREADY_ACTIVE = "already_active"
    NAME_TAKEN = "name_taken"           # another active category already has that name
    FAMILY_FULL = "family_full"


class RemoveCategoryResult(enum.Enum):
    """What remove_category did."""
    REMOVED = "removed"
    ALREADY_REMOVED = "already_removed"
    NO_SUCH_CATEGORY = "no_such_category"


class AddNominationResult(enum.Enum):
    """What add_user_nomination did."""
    ADDED = "added"
    ALREADY_NOMINATED = "already_nominated"     # they already have it in that category (ignoring case)
    CATEGORY_FULL = "category_full"             # it wouldn't fit in the category's box on the nomination form
    NO_SUCH_CATEGORY = "no_such_category"       # not a category in this year's awards


@dataclass(frozen=True)
class UserNomination:
    """One of a member's nominations, with its row ID so they can pick it to remove."""
    nomination_id: int
    category_id: str
    text: str


@dataclass(frozen=True)
class Win:
    """An award's winner. `tiebreak` is how a tie was settled, if there was one."""
    category_id: str
    winner: str
    tiebreak: str | None = None


@dataclass(frozen=True)
class PastWin:
    """A recorded win with its award's details. Awards that have since been removed are included."""
    year: int
    category_id: str
    award: str
    family: str
    family_order: int               # Daesang, Bonsang, Fun
    winner: str
    tiebreak: str | None
    artists: NomineeArtists


@dataclass(frozen=True)
class NomineeCredit:
    """A final nominee and who it counts for."""
    award_year: int
    category_id: str
    nominee: str
    artists: NomineeArtists


def get_user_nominations(award_year: int, user_id: int) -> dict[str, list[str]]:
    """A member's nominations for the year, by category ID, in the order they were entered."""
    with db_connection(Database.HMAS) as conn:
        rows = conn.execute("""
            SELECT category_id, nomination_text FROM hma_nominations
            WHERE award_year = ? AND user_id = ?
            ORDER BY id
        """, (award_year, user_id)).fetchall()

    nominations: dict[str, list[str]] = {}
    for category_id, text in rows:
        nominations.setdefault(category_id, []).append(text)
    return nominations

def replace_user_nominations(award_year: int, user_id: int, nominations: dict[str, list[str]]):
    """
    Replaces a member's nominations in the given categories (an empty list clears one), all in one
    transaction. Their nominations in other categories are left alone.
    """
    with db_connection(Database.HMAS) as conn:
        for category_id, texts in nominations.items():
            conn.execute("DELETE FROM hma_nominations WHERE award_year = ? AND user_id = ? AND category_id = ?",
                         (award_year, user_id, category_id))
            conn.executemany("""
                INSERT INTO hma_nominations (award_year, category_id, user_id, nomination_text)
                VALUES (?, ?, ?, ?)
            """, [(award_year, category_id, user_id, text) for text in texts])

def get_user_nomination_entries(award_year: int, user_id: int) -> list[UserNomination]:
    """A member's nominations for the year, in the order they were entered."""
    with db_connection(Database.HMAS) as conn:
        rows = conn.execute("""
            SELECT id, category_id, nomination_text FROM hma_nominations
            WHERE award_year = ? AND user_id = ?
            ORDER BY id
        """, (award_year, user_id)).fetchall()
    return [UserNomination(*row) for row in rows]

def add_user_nominations(award_year: int, user_id: int, category_id: str, texts: list[str],
                         max_category_length: int) -> list[AddNominationResult]:
    """
    Adds nominations, in order, after the member's others in an active category, all in one transaction,
    and says what happened to each (the results line up with `texts`). One they already have (ignoring
    case, counting those added just before it) is skipped, and so is one that would take their nominations
    there, one per line, past `max_category_length` characters (what the category's box on the nomination
    form holds, since the form is filled in with them). Nothing is added to a category that isn't active.
    """
    with db_connection(Database.HMAS) as conn:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            "SELECT 1 FROM hma_categories WHERE category_id = ? AND is_active = 1", (category_id,)).fetchone()
        if active is None:
            return [AddNominationResult.NO_SUCH_CATEGORY] * len(texts)

        existing = [row[0] for row in conn.execute("""
            SELECT nomination_text FROM hma_nominations
            WHERE award_year = ? AND user_id = ? AND category_id = ?
            ORDER BY id
        """, (award_year, user_id, category_id))]
        results = []
        for text in texts:
            if text.casefold() in {nominee.casefold() for nominee in existing}:
                results.append(AddNominationResult.ALREADY_NOMINATED)
            elif len("\n".join([*existing, text])) > max_category_length:
                results.append(AddNominationResult.CATEGORY_FULL)
            else:
                conn.execute("""
                    INSERT INTO hma_nominations (award_year, category_id, user_id, nomination_text)
                    VALUES (?, ?, ?, ?)
                """, (award_year, category_id, user_id, text))
                existing.append(text)
                results.append(AddNominationResult.ADDED)
        return results

def remove_user_nomination(award_year: int, user_id: int, nomination_id: int) -> UserNomination | None:
    """Deletes one of the member's nominations for the year. Returns it, or None if they have no such nomination."""
    with db_connection(Database.HMAS) as conn:
        row = conn.execute("""
            DELETE FROM hma_nominations
            WHERE id = ? AND award_year = ? AND user_id = ?
            RETURNING id, category_id, nomination_text
        """, (nomination_id, award_year, user_id)).fetchone()
    return UserNomination(*row) if row else None

def get_yearly_export_data(award_year: int) -> dict[str, dict[str, list[tuple[int, str]]]]:
    """Returns a nested dictionary grouping nominations by Family, then Category."""
    with db_connection(Database.HMAS) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT f.display_name, c.name, n.user_id, n.nomination_text
            FROM hma_nominations n
            JOIN hma_categories c ON n.category_id = c.category_id
            JOIN hma_families f ON c.family_id = f.family_id
            WHERE n.award_year = ?
            ORDER BY f.display_name, c.name, n.submitted_at
        """, (award_year,))

        results = {}
        for family_name, cat_name, u_id, text in cursor.fetchall():
            # Initialize the Family level if it doesn't exist
            if family_name not in results:
                results[family_name] = {}
            # Initialize the Category level if it doesn't exist
            if cat_name not in results[family_name]:
                results[family_name][cat_name] = []

            # Append the nomination
            results[family_name][cat_name].append((u_id, text))

        return results


def set_final_nominees(award_year: int, category_id: str, nominees: list[str],
                       artists: dict[str, NomineeArtists] | None = None) -> bool:
    """
    Wipes any existing final nominees for the given category/year (and who they counted for) and inserts the
    new vetted list. `artists` is who each one counts for. Returns False (changing nothing) if there is no
    such active category.
    """
    with db_connection(Database.HMAS) as conn:
        cursor = conn.cursor()

        cursor.execute("SELECT 1 FROM hma_categories WHERE category_id = ? AND is_active = 1", (category_id,))
        if cursor.fetchone() is None:
            return False

        # Clear out the old list
        cursor.execute("""
            DELETE FROM hma_final_nominees
            WHERE category_id = ? AND award_year = ?
        """, (category_id, award_year))

        # Insert the new pipe-separated list
        # We use executemany to do this in a single fast transaction
        cursor.executemany("""
            INSERT INTO hma_final_nominees (category_id, award_year, nominee_name)
            VALUES (?, ?, ?)
        """, [(category_id, award_year, name) for name in nominees])

        cursor.executemany("""
            INSERT INTO hma_nominee_artists (award_year, category_id, nominee_name, artist, relation)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
        """, [(award_year, category_id, name, artist, relation) for name, found in (artists or {}).items()
              for relation, acts in (("credited", found.credited), ("related", found.related)) for artist in acts])

    return True

def get_active_hma_categories() -> list[dict]:
    """
    The categories in this year's awards (removed ones are left out), Daesangs first, then Bonsangs,
    then Fun awards, each family sorted by name. Each row has category_id, name and family (its display name).
    """
    with db_connection(Database.HMAS, row_factory=True) as conn:
        cursor = conn.cursor()
        # The families were seeded in order (Daesang, Bonsang, Fun), so their rowid gives that order
        cursor.execute("""
            SELECT c.category_id, c.name, f.display_name AS family
            FROM hma_categories c
            JOIN hma_families f ON c.family_id = f.family_id
            WHERE c.is_active = 1
            ORDER BY f.rowid, c.name
        """)
        return [dict(row) for row in cursor.fetchall()]

def add_category(category_id: str, family_id: str, name: str) -> AddCategoryResult:
    """
    Adds an award category, or brings back a removed one with the same ID (taking the new name and
    family). Refuses a duplicate ID or name among the active categories, and a family that is full.
    """
    with db_connection(Database.HMAS) as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT is_active FROM hma_categories WHERE category_id = ?", (category_id,)).fetchone()
        if existing and existing[0]:
            return AddCategoryResult.ALREADY_ACTIVE

        same_name = conn.execute(
            "SELECT 1 FROM hma_categories WHERE is_active = 1 AND name = ? COLLATE NOCASE", (name,)).fetchone()
        if same_name:
            return AddCategoryResult.NAME_TAKEN

        in_family = conn.execute(
            "SELECT COUNT(*) FROM hma_categories WHERE is_active = 1 AND family_id = ?", (family_id,)).fetchone()[0]
        if in_family >= MAX_CATEGORIES_PER_FAMILY:
            return AddCategoryResult.FAMILY_FULL

        if existing:
            conn.execute("UPDATE hma_categories SET family_id = ?, name = ?, is_active = 1 WHERE category_id = ?",
                         (family_id, name, category_id))
            return AddCategoryResult.RESTORED

        conn.execute("INSERT INTO hma_categories (category_id, family_id, name, is_active) VALUES (?, ?, ?, 1)",
                     (category_id, family_id, name))
        return AddCategoryResult.ADDED

def remove_category(category_id: str) -> RemoveCategoryResult:
    """
    Takes a category out of the awards. Its row, nominations, finalists and votes are kept (other
    tables refer to it), so adding it again with the same ID brings it all back.
    """
    with db_connection(Database.HMAS) as conn:
        row = conn.execute("SELECT is_active FROM hma_categories WHERE category_id = ?", (category_id,)).fetchone()
        if row is None:
            return RemoveCategoryResult.NO_SUCH_CATEGORY
        if not row[0]:
            return RemoveCategoryResult.ALREADY_REMOVED
        conn.execute("UPDATE hma_categories SET is_active = 0 WHERE category_id = ?", (category_id,))
        return RemoveCategoryResult.REMOVED

def get_hma_ballots(award_year: int) -> dict[str, list[tuple[str, str | None, str | None]]]:
    """Every (1st, 2nd, 3rd choice) ballot cast for the year, by category ID. Up to 2023 some choices are None."""
    with db_connection(Database.HMAS) as conn:
        rows = conn.execute("""
            SELECT category_id, first_choice, second_choice, third_choice
            FROM hma_votes
            WHERE award_year = ?
        """, (award_year,)).fetchall()

    ballots: dict[str, list[tuple[str, str | None, str | None]]] = {}
    for category_id, first, second, third in rows:
        ballots.setdefault(category_id, []).append((first, second, third))
    return ballots

def save_hma_winners(award_year: int, wins: list[Win]) -> list[Win]:
    """
    Records the year's winners, all in one transaction (two for the same award share it). An award that
    already has a winner is left alone. Returns the wins that were saved.
    """
    with db_connection(Database.HMAS) as conn:
        conn.execute("BEGIN IMMEDIATE")
        decided = {row[0] for row in conn.execute(
            "SELECT category_id FROM hma_winners WHERE award_year = ?", (award_year,))}
        saved = [win for win in wins if win.category_id not in decided]
        for win in saved:
            conn.execute("""
                INSERT INTO hma_winners (award_year, category_id, winner_name, tiebreak) VALUES (?, ?, ?, ?)
            """, (award_year, win.category_id, win.winner, win.tiebreak))
        return saved

def get_hma_winners(award_year: int) -> list[Win]:
    """The year's winners, by category ID."""
    with db_connection(Database.HMAS) as conn:
        return [Win(*row) for row in conn.execute("""
            SELECT category_id, winner_name, tiebreak FROM hma_winners
            WHERE award_year = ? ORDER BY category_id, winner_name
        """, (award_year,))]

def get_past_wins() -> list[PastWin]:
    """Every recorded win of every year, newest first. A shared award has a row per winner."""
    with db_connection(Database.HMAS) as conn:
        rows = conn.execute("""
            SELECT w.award_year, w.category_id, c.name, f.display_name, f.rowid, w.winner_name, w.tiebreak
            FROM hma_winners w
            JOIN hma_categories c ON c.category_id = w.category_id
            JOIN hma_families f ON f.family_id = c.family_id
            ORDER BY w.award_year DESC, f.rowid, c.name, w.winner_name
        """).fetchall()
    artists = {(credit.award_year, credit.category_id, credit.nominee): credit.artists
               for credit in get_nominee_credits()}
    return [PastWin(*row, artists.get((row[0], row[1], row[5]), NomineeArtists(()))) for row in rows]

def get_nominee_credits() -> list[NomineeCredit]:
    """Who every final nominee of every year counts for, oldest first. Nominees without artists are left out."""
    with db_connection(Database.HMAS) as conn:
        rows = conn.execute("""
            SELECT award_year, category_id, nominee_name, artist, relation FROM hma_nominee_artists
            ORDER BY award_year, category_id, nominee_name, rowid
        """).fetchall()
    found: dict[tuple[int, str, str], dict[str, list[str]]] = {}
    for *nominee, artist, relation in rows:
        found.setdefault(tuple(nominee), {"credited": [], "related": []})[relation].append(artist)
    return [NomineeCredit(*nominee, NomineeArtists(tuple(artists["credited"]), tuple(artists["related"])))
            for nominee, artists in found.items()]

def count_hma_voters(award_year: int) -> int:
    """How many people cast at least one ballot for the year, in a category still in the awards."""
    with db_connection(Database.HMAS) as conn:
        return conn.execute("""
            SELECT COUNT(DISTINCT v.user_id)
            FROM hma_votes v
            JOIN hma_categories c ON c.category_id = v.category_id
            WHERE v.award_year = ? AND c.is_active = 1
        """, (award_year,)).fetchone()[0]

def get_user_hma_votes(award_year: int, user_id: int) -> dict:
    """Fetches a user's existing votes, keyed by category_id for instant lookups."""
    with db_connection(Database.HMAS, row_factory=True) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT category_id, first_choice, second_choice, third_choice
            FROM hma_votes
            WHERE user_id = ? AND award_year = ?
        """, (user_id, award_year))
        # Return a dictionary formatted like: {'soty': {'first_choice': 'IVE', ...}}
        return {row['category_id']: dict(row) for row in cursor.fetchall()}

def get_hma_final_nominees(award_year: int, category_id: str) -> list[str]:
    """Fetches the vetted list of final nominees for a specific category."""
    with db_connection(Database.HMAS) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT nominee_name FROM hma_final_nominees
            WHERE category_id = ? AND award_year = ?
            ORDER BY nominee_name COLLATE NOCASE
        """, (category_id, award_year))
        return [row[0] for row in cursor.fetchall()]

def save_hma_vote(award_year: int, user_id: int, category_id: str, first: str, second: str, third: str):
    """Saves or updates a user's ranked HMA ballot for a specific category."""
    with db_connection(Database.HMAS) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO hma_votes
            (user_id, award_year, category_id, first_choice, second_choice, third_choice)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, award_year, category_id, first, second, third))

def save_category_suggestion(award_year: int, user_id: int, username: str, new_cats: str, dropped_cats: str):
    """Saves or updates a user's HMA category suggestions."""
    with db_connection(Database.HMAS) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO hma_category_suggestions
            (user_id, award_year, username, new_categories, dropped_categories)
            VALUES (?, ?, ?, ?, ?)
        """, (user_id, award_year, username, new_cats, dropped_cats))

def get_user_category_suggestion(award_year: int, user_id: int) -> dict | None:
    """Fetches a user's existing suggestions to pre-fill the modal."""
    with db_connection(Database.HMAS, row_factory=True) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT new_categories, dropped_categories
            FROM hma_category_suggestions
            WHERE user_id = ? AND award_year = ?
        """, (user_id, award_year))
        row = cursor.fetchone()
        return dict(row) if row else None

def get_all_category_suggestions(award_year: int) -> list[dict]:
    """Fetches all suggestions for the award year to be exported."""
    with db_connection(Database.HMAS, row_factory=True) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM hma_category_suggestions WHERE award_year = ?", (award_year,))
        return [dict(row) for row in cursor.fetchall()]

def get_current_categories_by_family() -> dict[str, list[str]]:
    """Fetches all current active categories grouped by family name."""
    with db_connection(Database.HMAS) as conn:
        cursor = conn.cursor()
        # Updated to match your exact schema columns!
        cursor.execute("""
            SELECT f.display_name, c.name
            FROM hma_families f
            JOIN hma_categories c ON f.family_id = c.family_id
            WHERE c.is_active = 1
            ORDER BY f.display_name ASC, c.name ASC
        """)

        results = {}
        for family_name, category_name in cursor.fetchall():
            if family_name not in results:
                results[family_name] = []
            results[family_name].append(category_name)

        return results
