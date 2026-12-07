PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS tracks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    album TEXT,
    album_artist TEXT,
    duration_s REAL,
    genre TEXT,
    mbid TEXT,
    artist_key TEXT NOT NULL,
    title_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tracks_lookup ON tracks (artist_key, title_key);
CREATE INDEX IF NOT EXISTS tracks_mbid ON tracks (mbid);

CREATE TABLE IF NOT EXISTS source_tracks (
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    track_id TEXT NOT NULL REFERENCES tracks(id),
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    album TEXT,
    album_artist TEXT,
    duration_s REAL,
    genre TEXT,
    mbid TEXT,
    path TEXT,
    play_count INTEGER NOT NULL DEFAULT 0,
    skip_count INTEGER,
    last_played TEXT,
    raw_json TEXT,
    first_seen_at TEXT NOT NULL,
    synced_at TEXT NOT NULL,
    PRIMARY KEY (source, source_id)
);
CREATE INDEX IF NOT EXISTS source_tracks_track ON source_tracks (track_id);

CREATE TABLE IF NOT EXISTS track_map (
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    track_id TEXT NOT NULL REFERENCES tracks(id),
    method TEXT NOT NULL,
    confidence REAL NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (source, source_id)
);

CREATE TABLE IF NOT EXISTS plays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    track_id TEXT NOT NULL REFERENCES tracks(id),
    played_at TEXT NOT NULL,
    confidence TEXT NOT NULL,
    occurrence INTEGER NOT NULL DEFAULT 0,
    duration_s REAL,
    created_at TEXT NOT NULL,
    UNIQUE (source, source_id, played_at, occurrence)
);
CREATE INDEX IF NOT EXISTS plays_time ON plays (played_at);
CREATE INDEX IF NOT EXISTS plays_track ON plays (track_id);
CREATE INDEX IF NOT EXISTS plays_source ON plays (source, played_at);

CREATE TABLE IF NOT EXISTS legacy_plays (
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    track_id TEXT NOT NULL REFERENCES tracks(id),
    count INTEGER NOT NULL,
    last_played TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (source, source_id)
);
CREATE INDEX IF NOT EXISTS legacy_track ON legacy_plays (track_id);

CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    plays_added INTEGER NOT NULL DEFAULT 0,
    legacy_added INTEGER NOT NULL DEFAULT 0,
    message TEXT
);

CREATE TABLE IF NOT EXISTS overrides (
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    track_id TEXT NOT NULL REFERENCES tracks(id),
    created_at TEXT NOT NULL,
    PRIMARY KEY (source, source_id)
);
