"""The rules of a trivia night: how a game file is laid out, what clues are worth, wagers and prizes."""

import re
from dataclasses import dataclass

FINAL_ROUND = 3
CATEGORIES_PER_BOARD = 6
ROUND_VALUES = {1: (200, 400, 600, 800, 1000), 2: (400, 800, 1200, 1600, 2000)}
DAILY_DOUBLES = {1: 1, 2: 2}
MAX_PLAYERS = 8

# Hearts for 1st, 2nd and 3rd place, and for everyone else who played
PLACE_HEARTS = (15, 10, 5)
PLAYED_HEARTS = 3

# Even someone with nothing can wager up to this much
_LOWEST_WAGER_LIMIT = {1: 1000, 2: 2000, FINAL_ROUND: 1000}

# These keep a clue and its answer inside one Discord post, and a category inside its box on the board
MAX_LENGTHS = {"title": 80, "category": 40, "clue": 1000, "answer": 300, "media note": 300}

_ROUND_HEADINGS = {"round 1": 1, "round 2": 2, "final": FINAL_ROUND}
_VALUE = re.compile(r"(?P<value>\d+)\s*(?P<double>\*)?")


@dataclass(frozen=True)
class NewClue:
    """A clue read from a game file."""
    round: int
    category_position: int      # 1 is the leftmost category
    category: str
    value: int                  # 0 for the Final, which is only worth its wagers
    clue: str
    answer: str
    media: str | None = None
    is_daily_double: bool = False


@dataclass(frozen=True)
class GameFile:
    """A whole game read from a file."""
    title: str
    clues: list[NewClue]


class GameFileError(ValueError):
    """The file can't be used. `problems` says why, one line each."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def wager_limit(round_number: int, score: int) -> int:
    """The most a player can wager: their whole score, or the round's minimum limit if that is higher."""
    return max(score, _LOWEST_WAGER_LIMIT[round_number])


def wager_minimum(score: int) -> int:
    """The least a player can wager: 1, or nothing for someone without any points."""
    return 1 if score > 0 else 0


def places(scores: list[int]) -> list[int]:
    """The place each score earns. Equal scores share a place, and the next one is skipped (1, 1, 3)."""
    return [1 + sum(other > score for other in scores) for score in scores]


def hearts_for_place(place: int) -> int:
    """How many hearts finishing in this place earns."""
    return PLACE_HEARTS[place - 1] if place <= len(PLACE_HEARTS) else PLAYED_HEARTS


def read_game_file(text: str) -> GameFile:
    """
    Reads a game file:

        title: HallyU Trivia Night 5

        == Round 1
        # Cameos
        200 | The clue | The answer
        400 * | A Daily Double | The answer | a note only the host sees

        == Final
        # The category
        The clue | The answer

    Raises GameFileError, naming everything that is wrong, unless both boards and the Final are complete, each board
    has its usual number of Daily Doubles, and no board has the same category twice.
    """
    reader = _Reader()
    for number, line in enumerate(text.splitlines(), start=1):
        if line.strip():
            reader.read(number, line.strip())
    problems = reader.problems + _missing(reader)
    if problems:
        raise GameFileError(problems)
    return GameFile(reader.title, reader.clues)


class _Reader:
    """Goes through a game file line by line, remembering which round and category it is in."""

    def __init__(self):
        self.title = ""
        self.round: int | None = None
        self.categories: dict[int, list[str]] = {1: [], 2: [], FINAL_ROUND: []}
        self.clues: list[NewClue] = []
        self.double_lines: dict[int, list[int]] = {1: [], 2: []}    # the lines marked as Daily Doubles
        self.problems: list[str] = []

    def read(self, number: int, line: str):
        """Reads one line that isn't blank."""
        if line.startswith("=="):
            self._read_round(number, line)
        elif self.round is None:
            self._read_title(number, line)
        elif line.startswith("#"):
            self._read_category(number, " ".join(line.lstrip("#").split()))
        elif not self.categories[self.round]:
            self._problem(number, "this clue comes before the round's first category (`# Name`)")
        else:
            self._read_clue(number, line)

    def _problem(self, number: int, text: str):
        self.problems.append(f"Line {number}: {text}")

    def _fits(self, number: int, what: str, text: str) -> bool:
        """Whether a piece of text is there and short enough. If not, that is noted as a problem."""
        if text and len(text) <= MAX_LENGTHS[what]:
            return True
        self._problem(number, f"the {what} is {len(text)} characters, but the most is {MAX_LENGTHS[what]}"
                      if text else f"the {what} is empty")
        return False

    def _read_title(self, number: int, line: str):
        label, _, title = line.partition(":")
        if label.strip().lower() != "title":
            self._problem(number, "expected `title: ...` and then `== Round 1`")
        elif self._fits(number, "title", title.strip()):
            self.title = title.strip()

    def _read_round(self, number: int, line: str):
        heading = " ".join(line.strip("= ").lower().split())
        if heading in _ROUND_HEADINGS:
            self.round = _ROUND_HEADINGS[heading]
        else:
            self._problem(number, "a round is `== Round 1`, `== Round 2` or `== Final`")

    def _read_category(self, number: int, name: str):
        if not self._fits(number, "category", name):
            return
        # The board shows names in capitals, so ones that only differ in case look the same
        if name.casefold() in (other.casefold() for other in self.categories[self.round]):
            self._problem(number, f"this round already has a category called {name}")
        self.categories[self.round].append(name)

    def _read_clue(self, number: int, line: str):
        parts = [part.strip() for part in line.split("|")]
        value, is_double = 0, False
        if self.round != FINAL_ROUND:
            match = _VALUE.fullmatch(parts.pop(0))
            if match and match["double"]:
                self.double_lines[self.round].append(number)
            if not match or int(match["value"]) not in ROUND_VALUES[self.round]:
                self._problem(number, f"a round {self.round} clue starts with one of "
                                      f"{', '.join(map(str, ROUND_VALUES[self.round]))}")
                return
            value, is_double = int(match["value"]), bool(match["double"])
        if len(parts) not in (2, 3):
            self._problem(number, "a clue is `value | clue | answer`, with an optional `| media note` "
                                  "(the Final has no value). `|` can't be used inside the text")
            return

        checks = [self._fits(number, "clue", parts[0]), self._fits(number, "answer", parts[1])]
        media = parts[2] if len(parts) == 3 and parts[2] else None
        if media:
            checks.append(self._fits(number, "media note", media))
        if all(checks):
            names = self.categories[self.round]
            self.clues.append(NewClue(self.round, len(names), names[-1], value, parts[0], parts[1], media, is_double))


def _missing(reader: _Reader) -> list[str]:
    """What the file needs before it is a complete game."""
    problems = [] if reader.title else ["There is no title. Start the file with `title: ...`."]
    for round_number, values in ROUND_VALUES.items():
        names = reader.categories[round_number]
        if len(names) != CATEGORIES_PER_BOARD:
            problems.append(f"Round {round_number} has {len(names)} categories, not {CATEGORIES_PER_BOARD}.")
        for position, name in enumerate(names, start=1):
            found = sorted(clue.value for clue in reader.clues
                           if (clue.round, clue.category_position) == (round_number, position))
            if found != list(values):
                problems.append(f"Round {round_number}, {name}: needs one clue each for "
                                f"{', '.join(map(str, values))}, but has {', '.join(map(str, found)) or 'none'}.")
        doubles, expected = reader.double_lines[round_number], DAILY_DOUBLES[round_number]
        if names and len(doubles) != expected:
            fix = (f"Remove a `*`: they are on lines {', '.join(map(str, doubles))}." if len(doubles) > expected
                   else "Mark one with `*` after its value.")
            problems.append(f"Round {round_number} needs {expected} Daily Double{'s' if expected > 1 else ''}, "
                            f"but has {len(doubles)}. {fix}")
    finals = sum(clue.round == FINAL_ROUND for clue in reader.clues)
    if len(reader.categories[FINAL_ROUND]) != 1 or finals != 1:
        problems.append("The Final needs exactly one category with one clue.")
    return problems
