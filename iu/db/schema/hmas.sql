-- The Award Families (Daesang, Bonsang, Fun)
CREATE TABLE IF NOT EXISTS hma_families (
    family_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL
);

-- The Categories (Linked to Families)
CREATE TABLE IF NOT EXISTS hma_categories (
    category_id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL,
    name TEXT NOT NULL,
    is_active BOOLEAN DEFAULT 1,
    FOREIGN KEY (family_id) REFERENCES hma_families(family_id) ON DELETE CASCADE
);

-- The Nominations (Linked to Categories)
CREATE TABLE IF NOT EXISTS hma_nominations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    award_year INTEGER NOT NULL,
    category_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    nomination_text TEXT NOT NULL,
    submitted_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (category_id) REFERENCES hma_categories(category_id) ON DELETE CASCADE
);

-- Seed the Families
INSERT OR IGNORE INTO hma_families (family_id, display_name) VALUES
('daesang', 'Daesang'),
('bonsang', 'Bonsang'),
('fun', 'Fun');

-- Seed the Daesangs
INSERT OR IGNORE INTO hma_categories (category_id, family_id, name, is_active) VALUES
('aoty', 'daesang', 'Album of the Year', 1),
('aroty', 'daesang', 'Artist of the Year', 1),
('soty', 'daesang', 'Song of the Year', 1),
('mvoty', 'daesang', 'Music Video of the Year', 1);

-- Seed the Bonsangs
INSERT OR IGNORE INTO hma_categories (category_id, family_id, name, is_active) VALUES
('best_bg', 'bonsang', 'Best Boy Group', 1),
('best_gg', 'bonsang', 'Best Girl Group', 1),
('best_m_solo', 'bonsang', 'Best Male Soloist', 1),
('best_f_solo', 'bonsang', 'Best Female Soloist', 1),
('best_band', 'bonsang', 'Best Band', 1),
('best_subunit', 'bonsang', 'Best Sub-unit', 1),
('best_collab', 'bonsang', 'Best Collaboration', 1),
('best_bg_choreo', 'bonsang', 'Best Boy Group Choreography', 1),
('best_gg_choreo', 'bonsang', 'Best Girl Group Choreography', 1),
('best_b_track', 'bonsang', 'Best B-Track', 1),
('best_ost', 'bonsang', 'Best OST', 1),
('best_vocal_cover', 'bonsang', 'Best Vocal Cover', 1),
('best_dance_cover', 'bonsang', 'Best Dance Cover', 1),
('best_non_kr', 'bonsang', 'Best Non-Korean Release', 1),
('best_revival', 'bonsang', 'Best Revival', 1),
('best_m_rookie', 'bonsang', 'Best Male Rookie', 1),
('best_f_rookie', 'bonsang', 'Best Female Rookie', 1);

-- Seed the Fun Awards
INSERT OR IGNORE INTO hma_categories (category_id, family_id, name, is_active) VALUES
('meme_cb', 'fun', 'Most Meme-worthy Comeback', 1),
('anime_hair', 'fun', 'Best Anime Hair', 1),
('missed_group', 'fun', 'Most Missed Group', 1),
('concept_change', 'fun', 'Biggest Concept Change', 1),
('crazy_lyric', 'fun', 'Craziest English Lyric', 1),
('unique_mv', 'fun', 'Most Unique Music Video Concept', 1);

-- Awards that have been retired, kept for the years they were given out
INSERT OR IGNORE INTO hma_categories (category_id, family_id, name, is_active) VALUES
('best_soloist', 'bonsang', 'Best Soloist', 0),
('rookie', 'bonsang', 'Rookie of the Year', 0),
('least_bad_label', 'fun', 'Least Bad Label', 0),
('music_show_win', 'fun', 'Best Music Show Win Reaction', 0),
('golden_cover', 'fun', 'Best "Golden" Cover', 0),
('your_idol_cover', 'fun', 'Best "Your Idol" Cover', 0);

CREATE TABLE IF NOT EXISTS hma_final_nominees (
    category_id TEXT NOT NULL,
    award_year INTEGER NOT NULL,
    nominee_name TEXT NOT NULL,
    PRIMARY KEY (category_id, award_year, nominee_name),
    FOREIGN KEY (category_id) REFERENCES hma_categories(category_id) ON DELETE CASCADE
);

-- The ballot form asks for all three choices, but the Google Forms used up to 2023 allowed fewer (NULL).
-- Keep in step with BALLOT_TABLES in db/initialize.py.
CREATE TABLE IF NOT EXISTS hma_votes (
    user_id INTEGER NOT NULL,
    award_year INTEGER NOT NULL,
    category_id TEXT NOT NULL,
    first_choice TEXT NOT NULL,
    second_choice TEXT,
    third_choice TEXT,
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, award_year, category_id)
);

CREATE TABLE IF NOT EXISTS hma_category_suggestions (
    user_id INTEGER NOT NULL,
    award_year INTEGER NOT NULL,
    username TEXT NOT NULL,
    new_categories TEXT,
    dropped_categories TEXT,
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, award_year)
);

-- Who won each award. Usually one row per award; a shared win has several. Stored rather than counted
-- from hma_votes because a tie can be settled outside the ballots (tiebreak says how, NULL for no tie).
CREATE TABLE IF NOT EXISTS hma_winners (
    award_year INTEGER NOT NULL,
    category_id TEXT NOT NULL,
    winner_name TEXT NOT NULL,
    tiebreak TEXT,
    PRIMARY KEY (award_year, category_id, winner_name),
    FOREIGN KEY (category_id) REFERENCES hma_categories(category_id) ON DELETE CASCADE
);

-- Who each nominee (and so each winner) counts for, from how it is written in /hma-set-nominees.
-- 'credited': an artist the nominee names (Yeji, or each side of a collaboration).
-- 'related': the group given in brackets, "Yeji (Itzy)". An act's own nominations are its credited rows;
-- with its members and sub-units, count both. A nominee that isn't an artist (a label) has no rows.
CREATE TABLE IF NOT EXISTS hma_nominee_artists (
    award_year INTEGER NOT NULL,
    category_id TEXT NOT NULL,
    nominee_name TEXT NOT NULL,
    artist TEXT NOT NULL,
    relation TEXT NOT NULL CHECK (relation IN ('credited', 'related')),
    PRIMARY KEY (award_year, category_id, nominee_name, artist),
    FOREIGN KEY (category_id, award_year, nominee_name)
        REFERENCES hma_final_nominees(category_id, award_year, nominee_name) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_hma_nominee_artists_artist ON hma_nominee_artists(artist);
