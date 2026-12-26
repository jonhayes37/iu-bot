-- A trivia night. 'ready' games have been uploaded and can still be replaced; one game is played at a time.
CREATE TABLE IF NOT EXISTS trivia_games (
    game_id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL UNIQUE COLLATE NOCASE,
    status TEXT NOT NULL DEFAULT 'ready' CHECK (status IN ('ready', 'playing', 'finished')),
    host_id INTEGER,
    thread_id INTEGER,
    picker_id INTEGER,              -- who picks the next clue; NULL until the host starts the first board
    current_clue_id INTEGER,        -- the clue being played, or the last one until another is picked
    board_message_id INTEGER,
    clue_message_id INTEGER,
    panel_message_id INTEGER,       -- the host's panel, in their DMs
    hearts_awarded INTEGER NOT NULL DEFAULT 0
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_trivia_one_playing ON trivia_games(status) WHERE status = 'playing';

CREATE TABLE IF NOT EXISTS trivia_players (
    game_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY (game_id, user_id),
    FOREIGN KEY (game_id) REFERENCES trivia_games(game_id) ON DELETE CASCADE
);

-- Every clue of a game. Round 3 is the Final, which has a single clue with a value of 0.
CREATE TABLE IF NOT EXISTS trivia_clues (
    clue_id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id INTEGER NOT NULL,
    round INTEGER NOT NULL CHECK (round IN (1, 2, 3)),
    category_position INTEGER NOT NULL,
    category TEXT NOT NULL,
    value INTEGER NOT NULL,
    clue TEXT NOT NULL,
    answer TEXT NOT NULL,
    media TEXT,
    is_daily_double INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'hidden'
        CHECK (status IN ('hidden', 'wagering', 'reading', 'open', 'judging', 'done')),
    picked_by INTEGER,
    UNIQUE (game_id, round, category_position, value),
    FOREIGN KEY (game_id) REFERENCES trivia_games(game_id) ON DELETE CASCADE
);

-- One row per player per clue, so nobody can buzz in twice: their buzz or wager, and the host's ruling.
-- Scores are never stored: they are the sum of these points and the adjustments.
CREATE TABLE IF NOT EXISTS trivia_answers (
    clue_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    press_id INTEGER,               -- Discord's ID for the button press, which grows with time
    wager INTEGER,
    response TEXT,                  -- what they typed in the Final
    ruling TEXT CHECK (ruling IN ('right', 'wrong')),
    ruling_number INTEGER,          -- 1 for the clue's first ruling, so the latest can be undone
    points INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (clue_id, user_id),
    FOREIGN KEY (clue_id) REFERENCES trivia_clues(clue_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS trivia_adjustments (
    adjustment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    points INTEGER NOT NULL,
    FOREIGN KEY (game_id, user_id) REFERENCES trivia_players(game_id, user_id) ON DELETE CASCADE
);
