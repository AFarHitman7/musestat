from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from musestat.db import Database
from musestat.sync import sync_all, sync_musicbee, sync_navidrome


class FakeMusicBee:
    rows: list[dict] = []

    def __init__(self, *args, **kwargs):
        pass

    def source_tracks(self):
        return list(self.rows)


def mb_row(url: str, title: str, artist: str, count: int, last: datetime | None) -> dict:
    return {
        "source_id": url,
        "title": title,
        "artist": artist,
        "album": "Album",
        "album_artist": artist,
        "duration_s": 200.0,
        "genre": "Test",
        "mbid": "",
        "path": url,
        "play_count": count,
        "skip_count": 0,
        "last_played": last,
    }


def counts(db: Database, source: str) -> tuple[int, int]:
    conn = db.connect()
    plays = conn.execute("SELECT COUNT(*) AS n FROM plays WHERE source=?", (source,)).fetchone()["n"]
    legacy = conn.execute(
        "SELECT COALESCE(SUM(count),0) AS n FROM legacy_plays WHERE source=?", (source,)
    ).fetchone()["n"]
    return int(plays), int(legacy)


def test_musicbee_anchor_delta_and_legacy(cfg, db, monkeypatch):
    import musestat.sources.adapters as adapters_module

    monkeypatch.setattr(adapters_module, "MusicBeeClient", FakeMusicBee)
    now = datetime.now(timezone.utc)
    FakeMusicBee.rows = [
        mb_row("C:/music/a.flac", "Goodbye Weekend", "Mac DeMarco", 3, now),
        mb_row("C:/music/b.flac", "Untouched", "Nobody", 0, None),
    ]
    first = sync_musicbee(cfg, db)
    assert first.ok
    assert counts(db, "musicbee") == (1, 2)
    assert first.plays_added == 1
    assert first.legacy_added == 2

    second = sync_musicbee(cfg, db)
    assert second.plays_added == 0
    assert counts(db, "musicbee") == (1, 2)

    FakeMusicBee.rows = [
        mb_row("C:/music/a.flac", "Goodbye Weekend", "Mac DeMarco", 4, now + timedelta(minutes=3)),
        mb_row("C:/music/b.flac", "Untouched", "Nobody", 0, None),
        mb_row("C:/music/c.flac", "Legacy only", "Someone", 2, None),
    ]
    third = sync_musicbee(cfg, db)
    assert third.plays_added == 1
    assert third.legacy_added == 2
    assert counts(db, "musicbee") == (2, 4)

    conn = db.connect()
    a = conn.execute("SELECT * FROM source_tracks WHERE source_id='C:/music/a.flac'").fetchone()
    assert a["play_count"] == 4
    legacy = conn.execute("SELECT count FROM legacy_plays WHERE source_id='C:/music/a.flac'").fetchone()
    assert legacy["count"] == 2


def test_navidrome_same_timestamp_occurrences_are_preserved(cfg, db, navidrome_db):
    cfg.navidrome.db_path = str(navidrome_db)
    cfg.navidrome.user = "listener"
    ts = 1_790_000_000
    conn = sqlite3.connect(navidrome_db)
    conn.executemany(
        "INSERT INTO scrobbles VALUES (?,?,?)",
        [("m1", "u1", ts), ("m1", "u1", ts), ("m2", "u1", ts + 60)],
    )
    conn.commit()
    conn.close()

    first = sync_navidrome(cfg, db)
    assert first.ok
    assert first.plays_added == 3
    assert counts(db, "navidrome") == (3, 0)

    second = sync_navidrome(cfg, db)
    assert second.plays_added == 0
    assert counts(db, "navidrome") == (3, 0)

    conn = sqlite3.connect(navidrome_db)
    conn.execute("INSERT INTO scrobbles VALUES ('m1','u1',?)", (ts,))
    conn.commit()
    conn.close()

    third = sync_navidrome(cfg, db)
    assert third.plays_added == 1
    assert counts(db, "navidrome") == (4, 0)
    rows = db.connect().execute(
        "SELECT occurrence,confidence FROM plays WHERE source='navidrome' AND source_id='m1' AND played_at=? ORDER BY occurrence",
        (datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),),
    ).fetchall()
    assert [r["occurrence"] for r in rows] == [0, 1, 2]
    assert {r["confidence"] for r in rows} == {"ambiguous"}


def test_sync_all_is_idempotent(cfg, db, navidrome_db, monkeypatch):
    import musestat.sources.adapters as adapters_module

    monkeypatch.setattr(adapters_module, "MusicBeeClient", FakeMusicBee)
    FakeMusicBee.rows = [
        mb_row("C:/music/a.flac", "Goodbye Weekend", "Mac DeMarco", 1, datetime.now(timezone.utc))
    ]
    cfg.navidrome.db_path = str(navidrome_db)
    cfg.navidrome.user = "listener"
    conn = sqlite3.connect(navidrome_db)
    conn.execute("INSERT INTO scrobbles VALUES ('m3','u1',?)", (1_790_000_000,))
    conn.commit()
    conn.close()

    first = sync_all(cfg, db, "all")
    assert all(r.ok for r in first)
    second = sync_all(cfg, db, "all")
    assert all(r.plays_added == 0 for r in second)
    assert counts(db, "musicbee") == (1, 0)
    assert counts(db, "navidrome") == (1, 0)


def test_missing_sources_report_instead_of_raising(cfg, db):
    cfg.navidrome.db_path = "Z:/does/not/exist.db"
    result = sync_navidrome(cfg, db)
    assert not result.ok
    assert "not found" in result.message.lower() or "does not exist" in result.message.lower()
