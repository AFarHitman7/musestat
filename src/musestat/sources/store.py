from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from ..db import Database, iso_utc, utcnow
from ..identity import IdentityResolver
from ..normalize import display
from .base import SourcePlay, SourceTrack, SyncResult


def start_run(conn: sqlite3.Connection, source_id: str) -> int:
    cur = conn.execute(
        "INSERT INTO sync_runs(source,started_at,status) VALUES(?,?,?)",
        (source_id, utcnow(), "running"),
    )
    return int(cur.lastrowid)


def finish_run(conn: sqlite3.Connection, run_id: int, result: SyncResult) -> None:
    conn.execute(
        """UPDATE sync_runs SET finished_at=?,status=?,plays_added=?,legacy_added=?,message=?
           WHERE id=?""",
        (
            utcnow(),
            "ok" if result.ok else "error",
            result.plays_added,
            result.legacy_added,
            result.message[:2000],
            run_id,
        ),
    )


def ensure_source_track(
    conn: sqlite3.Connection,
    resolver: IdentityResolver,
    track: SourceTrack,
) -> tuple[str, sqlite3.Row | None]:
    existing = conn.execute(
        "SELECT * FROM source_tracks WHERE source=? AND source_id=?",
        (track.source, track.source_id),
    ).fetchone()
    resolved = resolver.resolve(
        source=track.source,
        source_id=track.source_id,
        title=display(track.title, "Unknown title"),
        artist=display(track.artist, "Unknown artist"),
        album=track.album,
        album_artist=track.album_artist,
        duration_s=track.duration_s,
        genre=track.genre,
        mbid=track.mbid,
    )
    now = utcnow()
    conn.execute(
        """INSERT INTO source_tracks
           (source,source_id,track_id,title,artist,album,album_artist,duration_s,genre,mbid,
            path,play_count,skip_count,last_played,raw_json,first_seen_at,synced_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(source,source_id) DO UPDATE SET
             track_id=excluded.track_id, title=excluded.title, artist=excluded.artist,
             album=excluded.album, album_artist=excluded.album_artist,
             duration_s=excluded.duration_s, genre=excluded.genre, mbid=excluded.mbid,
             path=excluded.path, play_count=excluded.play_count,
             skip_count=excluded.skip_count, last_played=excluded.last_played,
             raw_json=excluded.raw_json, synced_at=excluded.synced_at""",
        (
            track.source,
            track.source_id,
            resolved.track_id,
            display(track.title, "Unknown title"),
            display(track.artist, "Unknown artist"),
            track.album,
            track.album_artist,
            track.duration_s,
            track.genre,
            track.mbid,
            track.path,
            track.play_count,
            track.skip_count,
            iso_utc(track.last_played) if track.last_played else None,
            json.dumps(track.raw, ensure_ascii=False, default=str)[:20000],
            existing["first_seen_at"] if existing else now,
            now,
        ),
    )
    conn.execute(
        """INSERT INTO track_map(source,source_id,track_id,method,confidence,updated_at)
           VALUES(?,?,?,?,?,?)
           ON CONFLICT(source,source_id) DO UPDATE SET
             track_id=excluded.track_id, method=excluded.method,
             confidence=excluded.confidence, updated_at=excluded.updated_at""",
        (track.source, track.source_id, resolved.track_id, resolved.method, resolved.confidence, now),
    )
    return resolved.track_id, existing


def existing_play_count(conn: sqlite3.Connection, play: SourcePlay) -> int:
    row = conn.execute(
        """SELECT COUNT(*) AS n FROM plays
           WHERE source=? AND source_id=? AND played_at=?""",
        (play.source, play.source_id, iso_utc(play.played_at)),
    ).fetchone()
    return int(row["n"])


def add_plays(conn: sqlite3.Connection, track_id: str, plays: list[SourcePlay]) -> int:
    added = 0
    for play in plays:
        cursor = conn.execute(
            """INSERT OR IGNORE INTO plays
               (source,source_id,track_id,played_at,confidence,occurrence,duration_s,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (
                play.source,
                play.source_id,
                track_id,
                iso_utc(play.played_at),
                play.confidence,
                play.occurrence,
                play.duration_s,
                utcnow(),
            ),
        )
        added += cursor.rowcount
    return added


def add_group(
    conn: sqlite3.Connection,
    track_id: str,
    source: str,
    source_id: str,
    played_at: datetime,
    occurrences: int,
    *,
    confidence: str = "exact",
    duration_s: float | None = None,
) -> int:
    """Add occurrence N of a play group, preserving repeats with one timestamp."""
    base = existing_play_count(
        conn, SourcePlay(source, source_id, played_at, 0, confidence)
    )
    if occurrences <= base:
        return 0
    plays = [
        SourcePlay(
            source,
            source_id,
            played_at,
            index,
            "ambiguous" if occurrences > 1 else confidence,
            duration_s,
        )
        for index in range(base, occurrences)
    ]
    return add_plays(conn, track_id, plays)


def upsert_legacy(
    conn: sqlite3.Connection, track: SourceTrack, track_id: str, count: int
) -> int:
    if count <= 0:
        return 0
    conn.execute(
        """INSERT INTO legacy_plays(source,source_id,track_id,count,last_played,updated_at)
           VALUES(?,?,?,?,?,?)
           ON CONFLICT(source,source_id) DO UPDATE SET
             track_id=excluded.track_id, count=excluded.count,
             last_played=excluded.last_played, updated_at=excluded.updated_at""",
        (
            track.source,
            track.source_id,
            track_id,
            count,
            iso_utc(track.last_played) if track.last_played else None,
            utcnow(),
        ),
    )
    return count


def track_ids_for_source(conn: sqlite3.Connection, source: str) -> dict[str, str]:
    return {
        row["source_id"]: row["track_id"]
        for row in conn.execute(
            "SELECT source_id,track_id FROM source_tracks WHERE source=?", (source,)
        )
    }


def duration_for_source_track(
    conn: sqlite3.Connection, source: str, source_id: str
) -> float | None:
    row = conn.execute(
        "SELECT duration_s FROM source_tracks WHERE source=? AND source_id=?",
        (source, source_id),
    ).fetchone()
    return row["duration_s"] if row else None
