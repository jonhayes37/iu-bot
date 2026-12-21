CREATE TABLE IF NOT EXISTS eoy_top_songs (
    user_id INTEGER NOT NULL,
    award_year INTEGER NOT NULL,
    username TEXT NOT NULL,
    top_25_raw TEXT NOT NULL,
    top_25_clean TEXT NOT NULL,
    top_25_urls TEXT,
    hms_raw TEXT,
    hms_clean TEXT,
    hms_urls TEXT,
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, award_year)
);

-- The same lists, one row per song, for statistics. The artist and title are in one agreed spelling
-- (eoy_top_songs keeps them as typed). The artist is NULL for a line without "artist // title".
CREATE TABLE IF NOT EXISTS eoy_list_songs (
    award_year INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    section TEXT NOT NULL CHECK (section IN ('top_25', 'honourable_mention')),
    position INTEGER NOT NULL,
    artist TEXT,
    title TEXT NOT NULL,
    PRIMARY KEY (award_year, user_id, section, position),
    FOREIGN KEY (user_id, award_year) REFERENCES eoy_top_songs(user_id, award_year) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_eoy_list_songs_artist ON eoy_list_songs(artist, title);
