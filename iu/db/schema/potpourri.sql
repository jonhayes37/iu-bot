-- One row per K-Potpourri, past and upcoming
CREATE TABLE IF NOT EXISTS potpourri_events (
    number INTEGER PRIMARY KEY,             -- the 37 in "K-Potpourri 37"
    channel_id INTEGER,                     -- the post with the picks button (NULL for imported ones)
    message_id INTEGER,
    playlist_id TEXT UNIQUE,                -- the YouTube playlist, once it has been created
    picks_closed_at TIMESTAMP               -- NULL while members can still send picks
);

-- What members sent, in the order they want it played. Editing replaces a member's rows
CREATE TABLE IF NOT EXISTS potpourri_picks (
    number INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    position INTEGER NOT NULL,              -- 1 for the member's first pick
    video_id TEXT NOT NULL,
    title TEXT,                             -- NULL if YouTube couldn't be reached when it was sent
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (number, user_id, position),
    UNIQUE (number, video_id),              -- two members can't pick the same video for the same playlist
    FOREIGN KEY (number) REFERENCES potpourri_events(number) ON DELETE CASCADE
);

-- What each playlist is made of, in order: this, not potpourri_picks, decides what counts as already played.
-- It is saved before anything is sent to YouTube, so a playlist that stops partway can be carried on
CREATE TABLE IF NOT EXISTS potpourri_playlist_videos (
    number INTEGER NOT NULL,
    position INTEGER NOT NULL,              -- 1 for the first video
    video_id TEXT NOT NULL,
    user_id INTEGER,                        -- who picked it (NULL if unknown, for imported playlists)
    title TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'added', 'failed')),
    PRIMARY KEY (number, position),
    FOREIGN KEY (number) REFERENCES potpourri_events(number) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_potpourri_playlist_videos_video ON potpourri_playlist_videos(video_id);
