from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from musestat.config import Config
from musestat.db import Database


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    return Config(
        data_dir=tmp_path,
        db_path=tmp_path / "musestat.db",
        timezone="Asia/Kolkata",
    )


@pytest.fixture
def db(cfg: Config) -> Database:
    database = Database(cfg.db_path)
    database.connect()
    return database


@pytest.fixture
def navidrome_db(tmp_path: Path) -> Path:
    path = tmp_path / "navidrome.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE user (id TEXT PRIMARY KEY, user_name TEXT, name TEXT);
        CREATE TABLE media_file (
            id TEXT PRIMARY KEY, path TEXT, title TEXT, artist TEXT, album TEXT,
            album_artist TEXT, duration REAL, genre TEXT, mbz_recording_id TEXT,
            missing INTEGER DEFAULT 0
        );
        CREATE TABLE scrobbles (
            media_file_id TEXT NOT NULL, user_id TEXT NOT NULL, submission_time INTEGER NOT NULL
        );
        CREATE TABLE goose_db_version (id INTEGER PRIMARY KEY, version_id INTEGER);
        INSERT INTO user VALUES ('u1','listener','listener');
        INSERT INTO goose_db_version VALUES (96, 20260117201522);
        """
    )
    conn.executemany(
        "INSERT INTO media_file VALUES (?,?,?,?,?,?,?,?,?,0)",
        [
            ("m1", "01 Goodbye Weekend.flac", "Goodbye Weekend", "Mac DeMarco", "Salad Days", "Mac DeMarco", 195.0, "Indie Rock", ""),
            ("m2", "02 Fly Me.flac", "Fly Me to the Moon - 2008 Remastered", "Frank Sinatra; Count Basie", "Nothing But The Best", "Frank Sinatra", 150.0, "Jazz", ""),
            ("m3", "03 Moment.flac", "The Moment", "Tame Impala", "Currents", "Tame Impala", 241.0, "Psychedelic", ""),
        ],
    )
    conn.commit()
    conn.close()
    return path


def insert_track(
    conn: sqlite3.Connection,
    track_id: str,
    title: str,
    artist: str,
    album: str = "",
    genre: str = "",
    duration: float | None = 200.0,
) -> None:
    from musestat.normalize import artist_key, title_key

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        """INSERT OR REPLACE INTO tracks
           (id,title,artist,album,album_artist,duration_s,genre,mbid,
            artist_key,title_key,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            track_id,
            title,
            artist,
            album,
            artist,
            duration,
            genre,
            None,
            artist_key(artist),
            title_key(title),
            now,
            now,
        ),
    )


def insert_play(
    conn: sqlite3.Connection,
    track_id: str,
    played_at: str,
    *,
    source: str = "navidrome",
    confidence: str = "exact",
    occurrence: int = 0,
    source_id: str | None = None,
) -> None:
    conn.execute(
        """INSERT INTO plays
           (source,source_id,track_id,played_at,confidence,occurrence,duration_s,created_at)
           VALUES(?,?,?,?,?,?,?,?)""",
        (
            source,
            source_id or track_id,
            track_id,
            played_at,
            confidence,
            occurrence,
            200.0,
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        ),
    )
