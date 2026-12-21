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

-- The final Top 100 of each year, as uploaded with /top-100-set. Stored rather than counted from
-- eoy_list_songs, because songs level on every count were put in order by a random draw.
-- artist is as the admin wrote it, with any group in brackets: "Dayoung (WJSN)". points can be unknown.
CREATE TABLE IF NOT EXISTS eoy_top_100 (
    award_year INTEGER NOT NULL,
    place INTEGER NOT NULL CHECK (place BETWEEN 1 AND 100),
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    points INTEGER,
    PRIMARY KEY (award_year, place)
);

-- Who each of those songs counts for, as in hma_nominee_artists (hmas.sql): 'credited' is an artist it
-- names, 'related' a group in brackets.
CREATE TABLE IF NOT EXISTS eoy_top_100_artists (
    award_year INTEGER NOT NULL,
    place INTEGER NOT NULL,
    artist TEXT NOT NULL,
    relation TEXT NOT NULL CHECK (relation IN ('credited', 'related')),
    PRIMARY KEY (award_year, place, artist),
    FOREIGN KEY (award_year, place) REFERENCES eoy_top_100(award_year, place) ON DELETE CASCADE
);
