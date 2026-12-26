"""Database logic for trivia nights.

A game is `ready` (uploaded) -> `playing` -> `finished`. Each clue is:

    hidden -> reading -> open -> judging -> done

- reading: only the host can see it. open: the buzzers (or the Final's answers) are live. judging: the host is
  ruling on the player at the front of the queue.
- A wrong answer with nobody left in the queue goes back to `open` for whoever hasn't answered.
- A Daily Double starts with `wagering` and goes from `reading` straight to `judging`: only its picker plays it.
- The Final is wagering -> open -> judging -> done.

Every change checks the state it starts from inside its own transaction and returns whether it happened, so a
double tap or an old button does nothing. Scores are added up from the rulings and adjustments, never stored.
"""

import enum
import random
import sqlite3
from dataclasses import dataclass, fields

from config import Database
from db.connection import db_connection
from db.merch import credit_hearts
from utils.trivia import FINAL_ROUND, MAX_PLAYERS, GameFile, hearts_for_place, places, wager_limit, wager_minimum


class GameStatus(enum.StrEnum):
    """Where a game is in its life."""
    READY = "ready"
    PLAYING = "playing"
    FINISHED = "finished"


class ClueStatus(enum.StrEnum):
    """Where a clue is in its life."""
    HIDDEN = "hidden"
    WAGERING = "wagering"
    READING = "reading"
    OPEN = "open"
    JUDGING = "judging"
    DONE = "done"


class Ruling(enum.StrEnum):
    """The host's verdict on an answer."""
    RIGHT = "right"
    WRONG = "wrong"


class SaveGameResult(enum.Enum):
    """Outcome of uploading a game."""
    ADDED = "added"
    REPLACED = "replaced"
    ALREADY_PLAYED = "already_played"


class StartResult(enum.Enum):
    """Outcome of starting a game."""
    STARTED = "started"
    NOT_READY = "not_ready"
    ANOTHER_IS_PLAYING = "another_is_playing"


class JoinResult(enum.Enum):
    """Outcome of joining a game."""
    JOINED = "joined"
    ALREADY_IN = "already_in"
    FULL = "full"
    NOT_PLAYING = "not_playing"


class BuzzResult(enum.Enum):
    """Outcome of pressing a buzzer."""
    BUZZED = "buzzed"
    ALREADY_BUZZED = "already_buzzed"
    NOT_A_PLAYER = "not_a_player"
    CLOSED = "closed"


@dataclass(frozen=True)
class Game:
    """A row of trivia_games."""
    game_id: int
    title: str
    status: GameStatus
    host_id: int | None
    thread_id: int | None
    picker_id: int | None
    current_clue_id: int | None
    board_message_id: int | None
    clue_message_id: int | None
    panel_message_id: int | None
    hearts_awarded: bool


@dataclass(frozen=True)
class Player:
    """Someone in a game, with their score so far."""
    user_id: int
    name: str
    score: int = 0


@dataclass(frozen=True)
class Clue:
    """A row of trivia_clues."""
    clue_id: int
    game_id: int
    round: int
    category_position: int
    category: str
    value: int
    clue: str
    answer: str
    media: str | None
    is_daily_double: bool
    status: ClueStatus
    picked_by: int | None

    @property
    def is_final(self) -> bool:
        """Whether this is the Final's clue."""
        return self.round == FINAL_ROUND


@dataclass(frozen=True)
class Answer:
    """A row of trivia_answers: one player's go at a clue."""
    clue_id: int
    user_id: int
    press_id: int | None
    wager: int | None
    response: str | None
    ruling: Ruling | None
    ruling_number: int | None
    points: int


@dataclass(frozen=True)
class Snapshot:
    """Everything about a game at one moment, for drawing the board, the clue and the host's panel."""
    game: Game
    players: list[Player]       # in the order they joined
    board: list[Clue]           # every clue of the round being played
    clue: Clue | None           # the clue being played, or the last one until another is picked
    answers: list[Answer]       # to that clue: first those ruled on, in order, then those waiting, next one first

    @property
    def round(self) -> int:
        """The round being played."""
        return self.board[0].round

    @property
    def waiting(self) -> list[Answer]:
        """Who is still to be ruled on, next one first."""
        return [answer for answer in self.answers if answer.ruling is None]

    @property
    def ruled(self) -> list[Answer]:
        """Who has been ruled on, in order."""
        return [answer for answer in self.answers if answer.ruling is not None]

    @property
    def in_progress(self) -> bool:
        """Whether a clue is being played right now."""
        return self.clue is not None and self.clue.status is not ClueStatus.DONE

    @property
    def is_over(self) -> bool:
        """Whether every clue, the Final included, has been played."""
        return self.round == FINAL_ROUND and self.board[0].status is ClueStatus.DONE

    def name(self, user_id: int | None) -> str:
        """A player's name."""
        return next((player.name for player in self.players if player.user_id == user_id), "Nobody")

    def score(self, user_id: int) -> int:
        """A player's score so far."""
        return next(player.score for player in self.players if player.user_id == user_id)


@dataclass(frozen=True)
class Standing:
    """How a player finished."""
    place: int
    user_id: int
    name: str
    score: int
    hearts: int                 # what the place earns, whether or not hearts were awarded


# --- Reading -----------------------------------------------------------------------------------

def _build(cls, row: sqlite3.Row, **changed):
    """A dataclass from the columns of a row, with some of them converted."""
    return cls(**{field.name: row[field.name] for field in fields(cls)} | changed)


def _game(row: sqlite3.Row) -> Game:
    return _build(Game, row, status=GameStatus(row["status"]), hearts_awarded=bool(row["hearts_awarded"]))


def _clue(row: sqlite3.Row) -> Clue:
    return _build(Clue, row, status=ClueStatus(row["status"]), is_daily_double=bool(row["is_daily_double"]))


def _answer(row: sqlite3.Row) -> Answer:
    return _build(Answer, row, ruling=Ruling(row["ruling"]) if row["ruling"] else None)


def get_games(status: GameStatus) -> list[Game]:
    """Every game with this status, newest first."""
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        return [_game(row) for row in conn.execute(
            "SELECT * FROM trivia_games WHERE status = ? ORDER BY game_id DESC", (status,))]


def get_playing_game() -> Game | None:
    """The game being played, if there is one."""
    return next(iter(get_games(GameStatus.PLAYING)), None)


def _players(conn: sqlite3.Connection, game_id: int) -> list[Player]:
    """A game's players in the order they joined, with their scores."""
    rows = conn.execute("""
        SELECT p.user_id, p.name,
               COALESCE((SELECT SUM(a.points) FROM trivia_answers a JOIN trivia_clues c ON c.clue_id = a.clue_id
                         WHERE c.game_id = p.game_id AND a.user_id = p.user_id), 0)
             + COALESCE((SELECT SUM(j.points) FROM trivia_adjustments j
                         WHERE j.game_id = p.game_id AND j.user_id = p.user_id), 0) AS score
        FROM trivia_players p WHERE p.game_id = ? ORDER BY p.rowid
    """, (game_id,))
    return [_build(Player, row) for row in rows]


def _find_clue(conn: sqlite3.Connection, clue_id: int | None) -> Clue | None:
    row = conn.execute("SELECT * FROM trivia_clues WHERE clue_id = ?", (clue_id,)).fetchone()
    return _clue(row) if row else None


def _answers(conn: sqlite3.Connection, clue: Clue) -> list[Answer]:
    """The answers to a clue: those ruled on in order, then by who buzzed first (in the Final, lowest score first)."""
    answers = [_answer(row) for row in conn.execute("SELECT * FROM trivia_answers WHERE clue_id = ?",
                                                    (clue.clue_id,))]
    scores = {player.user_id: player.score for player in _players(conn, clue.game_id)}

    def order(answer: Answer) -> tuple:
        if answer.ruling_number is not None:
            return (0, answer.ruling_number, 0)
        return (1, scores[answer.user_id] if clue.is_final else answer.press_id or 0, answer.user_id)
    return sorted(answers, key=order)


def _current_round(conn: sqlite3.Connection, game_id: int) -> int:
    """The first round with a clue left to play, or the Final when everything has been played."""
    return conn.execute("SELECT COALESCE(MIN(round), ?) FROM trivia_clues WHERE game_id = ? AND status != 'done'",
                        (FINAL_ROUND, game_id)).fetchone()[0]


def get_snapshot(game_id: int) -> Snapshot | None:
    """Everything needed to draw a game as it is now, or None if there is no such game."""
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        conn.execute("BEGIN")       # one consistent view, even if someone buzzes meanwhile
        row = conn.execute("SELECT * FROM trivia_games WHERE game_id = ?", (game_id,)).fetchone()
        if row is None:
            return None
        game = _game(row)
        board = [_clue(clue) for clue in conn.execute(
            "SELECT * FROM trivia_clues WHERE game_id = ? AND round = ? ORDER BY value, category_position",
            (game_id, _current_round(conn, game_id)))]
        clue = _find_clue(conn, game.current_clue_id)
        return Snapshot(game, _players(conn, game_id), board, clue, _answers(conn, clue) if clue else [])


# --- Before and after the clues ----------------------------------------------------------------

def save_game(game: GameFile) -> SaveGameResult:
    """Stores an uploaded game, instead of an earlier one with the same title that hasn't been started."""
    with db_connection(Database.TRIVIA) as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT status FROM trivia_games WHERE title = ?", (game.title,)).fetchone()
        if existing and existing[0] != GameStatus.READY:
            return SaveGameResult.ALREADY_PLAYED
        conn.execute("DELETE FROM trivia_games WHERE title = ?", (game.title,))
        game_id = conn.execute("INSERT INTO trivia_games (title) VALUES (?)", (game.title,)).lastrowid
        conn.executemany("""
            INSERT INTO trivia_clues
                (game_id, round, category_position, category, value, clue, answer, media, is_daily_double)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [(game_id, clue.round, clue.category_position, clue.category, clue.value, clue.clue, clue.answer,
               clue.media, clue.is_daily_double) for clue in game.clues])
        return SaveGameResult.REPLACED if existing else SaveGameResult.ADDED


def start_game(game_id: int, host_id: int, thread_id: int) -> StartResult:
    """Opens an uploaded game for players to join."""
    with db_connection(Database.TRIVIA) as conn:
        try:
            started = conn.execute("""
                UPDATE trivia_games SET status = 'playing', host_id = ?, thread_id = ?
                WHERE game_id = ? AND status = 'ready'
            """, (host_id, thread_id, game_id)).rowcount
        except sqlite3.IntegrityError:
            return StartResult.ANOTHER_IS_PLAYING
        return StartResult.STARTED if started else StartResult.NOT_READY


def undo_start(game_id: int) -> None:
    """Makes a game ready again when it couldn't be announced, forgetting anyone who joined."""
    with db_connection(Database.TRIVIA) as conn:
        conn.execute("UPDATE trivia_games SET status = 'ready', host_id = NULL, thread_id = NULL WHERE game_id = ?",
                     (game_id,))
        conn.execute("DELETE FROM trivia_players WHERE game_id = ?", (game_id,))


def join_game(game_id: int, user_id: int, name: str) -> JoinResult:
    """Adds a player to the game being played. Anyone can join until it ends, with a score of 0."""
    with db_connection(Database.TRIVIA) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM trivia_games WHERE game_id = ? AND status = 'playing'",
                            (game_id,)).fetchone():
            return JoinResult.NOT_PLAYING
        players = [row[0] for row in conn.execute("SELECT user_id FROM trivia_players WHERE game_id = ?", (game_id,))]
        if user_id in players:
            return JoinResult.ALREADY_IN
        if len(players) >= MAX_PLAYERS:
            return JoinResult.FULL
        conn.execute("INSERT INTO trivia_players (game_id, user_id, name) VALUES (?, ?, ?)", (game_id, user_id, name))
        return JoinResult.JOINED


def begin_first_board(game_id: int) -> bool:
    """Draws who picks first. False if the board has already begun or nobody has joined."""
    with db_connection(Database.TRIVIA) as conn:
        conn.execute("BEGIN IMMEDIATE")
        players = [row[0] for row in conn.execute("SELECT user_id FROM trivia_players WHERE game_id = ?", (game_id,))]
        return bool(players) and conn.execute("""
            UPDATE trivia_games SET picker_id = ? WHERE game_id = ? AND status = 'playing' AND picker_id IS NULL
        """, (random.choice(players), game_id)).rowcount > 0


def set_host(game_id: int, host_id: int) -> None:
    """Changes who runs the game."""
    with db_connection(Database.TRIVIA) as conn:
        conn.execute("UPDATE trivia_games SET host_id = ? WHERE game_id = ?", (host_id, game_id))


def set_board_message(game_id: int, message_id: int) -> None:
    """Remembers the post with the board."""
    with db_connection(Database.TRIVIA) as conn:
        conn.execute("UPDATE trivia_games SET board_message_id = ? WHERE game_id = ?", (message_id, game_id))


def set_clue_message(game_id: int, message_id: int | None) -> None:
    """Remembers the post with the current clue."""
    with db_connection(Database.TRIVIA) as conn:
        conn.execute("UPDATE trivia_games SET clue_message_id = ? WHERE game_id = ?", (message_id, game_id))


def set_panel_message(game_id: int, message_id: int) -> None:
    """Remembers the DM with the host's panel."""
    with db_connection(Database.TRIVIA) as conn:
        conn.execute("UPDATE trivia_games SET panel_message_id = ? WHERE game_id = ?", (message_id, game_id))


def adjust_score(game_id: int, user_id: int, points: int) -> bool:
    """Adds points to a player (or takes them away). False if they aren't in the game."""
    with db_connection(Database.TRIVIA) as conn:
        try:
            conn.execute("INSERT INTO trivia_adjustments (game_id, user_id, points) VALUES (?, ?, ?)",
                         (game_id, user_id, points))
        except sqlite3.IntegrityError:
            return False
        return True


def _standings(conn: sqlite3.Connection, game_id: int) -> list[Standing]:
    players = sorted(_players(conn, game_id), key=lambda player: -player.score)
    return [Standing(place, player.user_id, player.name, player.score, hearts_for_place(place))
            for place, player in zip(places([player.score for player in players]), players)]


def get_standings(game_id: int) -> list[Standing]:
    """Every player from first place to last."""
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        return _standings(conn, game_id)


def finish_game(game_id: int, award_hearts: bool) -> list[Standing] | None:
    """
    Ends the game and returns the final standings, or None if it had already ended.

    The hearts (merch database) are paid in the same transaction that ends the game, so they can't be paid
    twice, and a game never ends without paying them.
    """
    attached = (Database.MERCH,) if award_hearts else ()
    with db_connection(Database.TRIVIA, row_factory=True, attach=attached) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("UPDATE trivia_games SET status = 'finished', hearts_awarded = ? "
                            "WHERE game_id = ? AND status = 'playing'", (award_hearts, game_id)).rowcount:
            return None
        standings = _standings(conn, game_id)
        if award_hearts:
            title = conn.execute("SELECT title FROM trivia_games WHERE game_id = ?", (game_id,)).fetchone()["title"]
            for standing in standings:
                credit_hearts(conn, "IU bot", standing.user_id, standing.hearts,
                              f"Place {standing.place} in **{title}** [trivia:{game_id}]", schema="merch.")
        return standings


# --- Playing a clue ----------------------------------------------------------------------------

def _set_status(conn: sqlite3.Connection, clue: Clue, status: ClueStatus):
    conn.execute("UPDATE trivia_clues SET status = ? WHERE clue_id = ?", (status, clue.clue_id))


def _live_clue(conn: sqlite3.Connection, clue_id: int, *statuses: ClueStatus) -> Clue | None:
    """The clue, if it is the one being played in a game that isn't over and has one of these statuses."""
    clue = _find_clue(conn, clue_id)
    current = clue and conn.execute(
        "SELECT 1 FROM trivia_games WHERE game_id = ? AND status = 'playing' AND current_clue_id = ?",
        (clue.game_id, clue_id)).fetchone()
    return clue if current and clue.status in statuses else None


def pick_clue(clue_id: int) -> bool:
    """Starts a clue of the current round, as long as no other clue is being played."""
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        clue = _find_clue(conn, clue_id)
        if clue is None or clue.status is not ClueStatus.HIDDEN or clue.round != _current_round(conn, clue.game_id):
            return False
        game = _game(conn.execute("SELECT * FROM trivia_games WHERE game_id = ?", (clue.game_id,)).fetchone())
        playing = _find_clue(conn, game.current_clue_id)
        if game.status is not GameStatus.PLAYING or game.picker_id is None or (
                playing and playing.status is not ClueStatus.DONE):
            return False
        _set_status(conn, clue, ClueStatus.WAGERING if clue.is_daily_double or clue.is_final else ClueStatus.READING)
        conn.execute("UPDATE trivia_clues SET picked_by = ? WHERE clue_id = ?", (game.picker_id, clue_id))
        conn.execute("UPDATE trivia_games SET current_clue_id = ?, clue_message_id = NULL WHERE game_id = ?",
                     (clue_id, clue.game_id))
        return True


def skip_clues(game_id: int, clues_left: int) -> int | None:
    """
    Closes the clues nobody has picked on the board being played, lowest values first, until `clues_left` remain.
    Returns how many were skipped, or None if the board hasn't begun, a clue is being played or it's the Final.
    """
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        game = _game(conn.execute("SELECT * FROM trivia_games WHERE game_id = ?", (game_id,)).fetchone())
        playing = _find_clue(conn, game.current_clue_id)
        round_number = _current_round(conn, game_id)
        if (game.status is not GameStatus.PLAYING or game.picker_id is None or round_number == FINAL_ROUND
                or (playing and playing.status is not ClueStatus.DONE)):
            return None
        hidden = [row["clue_id"] for row in conn.execute(
            "SELECT clue_id FROM trivia_clues WHERE game_id = ? AND round = ? AND status = 'hidden' "
            "ORDER BY value, category_position", (game_id, round_number))]
        skipped = hidden[:max(len(hidden) - clues_left, 0)]
        conn.executemany("UPDATE trivia_clues SET status = 'done' WHERE clue_id = ?",
                         [(clue_id,) for clue_id in skipped])
        return len(skipped)


def save_wager(clue_id: int, user_id: int, amount: int) -> bool:
    """
    Saves a player's wager. False if they can't wager now, or it is outside what they are allowed. In the Final it
    can be changed until the clue is posted; a Daily Double goes on to be read as soon as its picker has wagered.
    """
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        clue = _live_clue(conn, clue_id, ClueStatus.WAGERING)
        if clue is None or (clue.is_daily_double and user_id != clue.picked_by):
            return False
        score = next((player.score for player in _players(conn, clue.game_id) if player.user_id == user_id), None)
        if score is None or not wager_minimum(score) <= amount <= wager_limit(clue.round, score):
            return False
        conn.execute("""
            INSERT INTO trivia_answers (clue_id, user_id, wager) VALUES (?, ?, ?)
            ON CONFLICT (clue_id, user_id) DO UPDATE SET wager = excluded.wager
        """, (clue_id, user_id, amount))
        if clue.is_daily_double:
            _set_status(conn, clue, ClueStatus.READING)
        return True


def post_clue(clue_id: int) -> bool:
    """Shows the players a clue the host has read out: buzzers open, or a Daily Double's picker is up."""
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        clue = _live_clue(conn, clue_id, ClueStatus.READING, ClueStatus.WAGERING)
        if clue is None or (clue.status is ClueStatus.WAGERING and not (clue.is_final and _answers(conn, clue))):
            return False
        _set_status(conn, clue, ClueStatus.JUDGING if clue.is_daily_double else ClueStatus.OPEN)
        return True


def buzz(clue_id: int, user_id: int, press_id: int) -> BuzzResult:
    """Puts a player in the queue to answer. The order comes from press_id, not from when this runs."""
    with db_connection(Database.TRIVIA) as conn:
        try:
            added = conn.execute("""
                INSERT INTO trivia_answers (clue_id, user_id, press_id)
                SELECT c.clue_id, p.user_id, ?
                FROM trivia_clues c
                JOIN trivia_games g ON g.game_id = c.game_id AND g.status = 'playing'
                JOIN trivia_players p ON p.game_id = c.game_id
                WHERE c.clue_id = ? AND p.user_id = ? AND c.status = 'open' AND c.round < ?
            """, (press_id, clue_id, user_id, FINAL_ROUND)).rowcount
        except sqlite3.IntegrityError:
            return BuzzResult.ALREADY_BUZZED
        if added:
            return BuzzResult.BUZZED
        is_player = conn.execute("""
            SELECT 1 FROM trivia_clues c JOIN trivia_players p ON p.game_id = c.game_id
            WHERE c.clue_id = ? AND p.user_id = ?
        """, (clue_id, user_id)).fetchone()
        return BuzzResult.CLOSED if is_player else BuzzResult.NOT_A_PLAYER


def save_response(clue_id: int, user_id: int, response: str) -> bool:
    """Saves (or changes) what a player who wagered answers in the Final. False once the answers are locked."""
    with db_connection(Database.TRIVIA) as conn:
        return conn.execute("""
            UPDATE trivia_answers SET response = ?
            WHERE clue_id = ? AND user_id = ? AND EXISTS (
                SELECT 1 FROM trivia_clues c JOIN trivia_games g ON g.game_id = c.game_id
                WHERE c.clue_id = trivia_answers.clue_id AND c.round = ? AND c.status = 'open'
                      AND g.status = 'playing')
        """, (response, clue_id, user_id, FINAL_ROUND)).rowcount > 0


def lock_answers(clue_id: int) -> bool:
    """Stops new buzzes (or Final answers) so the host can start ruling. False if nobody is waiting."""
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        clue = _live_clue(conn, clue_id, ClueStatus.OPEN)
        if clue is None or not any(answer.ruling is None for answer in _answers(conn, clue)):
            return False
        _set_status(conn, clue, ClueStatus.JUDGING)
        return True


def rule(clue_id: int, user_id: int, ruling: Ruling) -> bool:
    """
    Records the host's verdict and moves the clue on. Only the player at the front of the queue can be ruled on,
    so a second tap meant for them can't count for the next player.
    """
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        clue = _live_clue(conn, clue_id, ClueStatus.JUDGING)
        if clue is None:
            return False
        answers = _answers(conn, clue)
        waiting = [answer for answer in answers if answer.ruling is None]
        if waiting[0].user_id != user_id:
            return False

        is_right, wager = ruling is Ruling.RIGHT, waiting[0].wager
        if wager is None:
            points = clue.value if is_right else 0
        else:
            points = wager if is_right else -wager
        conn.execute("UPDATE trivia_answers SET ruling = ?, ruling_number = ?, points = ? "
                     "WHERE clue_id = ? AND user_id = ?",
                     (ruling, len(answers) - len(waiting) + 1, points, clue_id, user_id))

        if wager is None and is_right:
            conn.execute("UPDATE trivia_games SET picker_id = ? WHERE game_id = ?", (user_id, clue.game_id))
            _set_status(conn, clue, ClueStatus.DONE)
        elif len(waiting) == 1:
            can_reopen = wager is None and len(answers) < len(_players(conn, clue.game_id))
            _set_status(conn, clue, ClueStatus.OPEN if can_reopen else ClueStatus.DONE)
        return True


def close_unanswered(clue_id: int) -> bool:
    """Ends a clue nobody is going to get."""
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        clue = _live_clue(conn, clue_id, ClueStatus.OPEN)
        if clue is None or clue.is_final or any(answer.ruling is None for answer in _answers(conn, clue)):
            return False
        _set_status(conn, clue, ClueStatus.DONE)
        return True


def undo(clue_id: int) -> bool:
    """
    Takes back the last step of the current clue: a ruling, "nobody got it", locking the Final's answers, or
    picking a clue by mistake. Returns False if there is nothing to take back (the Final's wagers are kept).
    """
    with db_connection(Database.TRIVIA, row_factory=True) as conn:
        conn.execute("BEGIN IMMEDIATE")
        clue = _live_clue(conn, clue_id, *ClueStatus)
        if clue is None:
            return False
        if clue.is_final and clue.status is ClueStatus.WAGERING:
            return False
        if clue.status in (ClueStatus.WAGERING, ClueStatus.READING):
            conn.execute("DELETE FROM trivia_answers WHERE clue_id = ?", (clue_id,))
            conn.execute("UPDATE trivia_clues SET picked_by = NULL WHERE clue_id = ?", (clue_id,))
            conn.execute("UPDATE trivia_games SET current_clue_id = NULL WHERE game_id = ?", (clue.game_id,))
            _set_status(conn, clue, ClueStatus.HIDDEN)
            return True

        answers = _answers(conn, clue)
        ruled = [answer for answer in answers if answer.ruling is not None]
        nobody_got_it = (clue.status is ClueStatus.DONE and answers == ruled and not clue.is_final
                         and not clue.is_daily_double and len(ruled) < len(_players(conn, clue.game_id))
                         and all(answer.ruling is Ruling.WRONG for answer in ruled))
        locked_early = clue.is_final and clue.status is ClueStatus.JUDGING and not ruled
        if nobody_got_it or locked_early:
            _set_status(conn, clue, ClueStatus.OPEN)
        elif ruled:
            conn.execute("UPDATE trivia_answers SET ruling = NULL, ruling_number = NULL, points = 0 "
                         "WHERE clue_id = ? AND user_id = ?", (clue_id, ruled[-1].user_id))
            conn.execute("UPDATE trivia_games SET picker_id = ? WHERE game_id = ?", (clue.picked_by, clue.game_id))
            _set_status(conn, clue, ClueStatus.JUDGING)
        return nobody_got_it or locked_early or bool(ruled)
