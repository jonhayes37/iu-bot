-- db/schema/hall_of_fame_nominations.sql

CREATE TABLE IF NOT EXISTS hall_of_fame_nominations (
    user_id INTEGER NOT NULL,
    award_year INTEGER NOT NULL,
    username TEXT NOT NULL,
    nomination_text TEXT NOT NULL,
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, award_year)
);

CREATE TABLE IF NOT EXISTS hof_official_nominees (
    award_year INTEGER NOT NULL,
    nominee_name TEXT NOT NULL,
    PRIMARY KEY (award_year, nominee_name)
);

-- The ballot form asks for all three choices, but the Google Forms used up to 2023 allowed fewer (NULL).
CREATE TABLE IF NOT EXISTS hall_of_fame_votes (
    user_id INTEGER NOT NULL,
    award_year INTEGER NOT NULL,
    first_choice TEXT NOT NULL,
    second_choice TEXT,
    third_choice TEXT,
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, award_year)
);

-- Everyone inducted so far, shown on the nominations form so members don't nominate them again.
-- A name is in the Hall of Fame once (compared ignoring capitalisation).
CREATE TABLE IF NOT EXISTS hall_of_famers (
    name TEXT NOT NULL COLLATE NOCASE PRIMARY KEY,
    year_inducted INTEGER NOT NULL
);

-- Lifetime achievement awards, chosen by the admin (not voted on).
CREATE TABLE IF NOT EXISTS lifetime_achievers (
    name TEXT NOT NULL COLLATE NOCASE PRIMARY KEY,
    year_inducted INTEGER NOT NULL
);
