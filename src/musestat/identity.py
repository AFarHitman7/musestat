from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

from .db import Database
from .normalize import artist_key, display, loose_title, title_key


@dataclass
class ResolvedTrack:
    track_id: str
    method: str
    confidence: float


def _hash(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:16]


class IdentityResolver:
    """Resolve source tracks to one canonical track per recording.

    Matching order: manual override, MusicBrainz recording id, then
    artist + title with the nearest duration (within 8 seconds). The duration
    guard keeps live and remix versions separate without splitting the same
    recording across sources, where tags and MBIDs differ.
    """

    def __init__(self, db: Database):
        self.db = db
        self.conn = db.connect()
        self.by_name: dict[tuple[str, str], list[dict]] = {}
        self.by_loose: dict[tuple[str, str], list[dict]] = {}
        self.by_mbid: dict[str, str] = {}
        self.overrides: dict[tuple[str, str], str] = {}
        self._load()

    def _load(self) -> None:
        for row in self.conn.execute(
            "SELECT id,title,artist,album,duration_s,mbid,artist_key,title_key FROM tracks"
        ):
            self.by_name.setdefault((row["artist_key"], row["title_key"]), []).append(dict(row))
            self.by_loose.setdefault((row["artist_key"], loose_title(row["title"])), []).append(dict(row))
            if row["mbid"]:
                self.by_mbid[row["mbid"]] = row["id"]
        for row in self.conn.execute("SELECT source,source_id,track_id FROM overrides"):
            self.overrides[(row["source"], row["source_id"])] = row["track_id"]

    def resolve(
        self,
        *,
        source: str,
        source_id: str,
        title: str,
        artist: str,
        album: str | None = None,
        album_artist: str | None = None,
        duration_s: float | None = None,
        genre: str | None = None,
        mbid: str | None = None,
    ) -> ResolvedTrack:
        override = self.overrides.get((source, source_id))
        if override:
            return ResolvedTrack(override, "manual", 1.0)

        title = display(title, "Unknown title")
        artist = display(artist, "Unknown artist")
        ak, tk = artist_key(artist), title_key(title)
        candidates = self.by_name.get((ak, tk), [])
        if not candidates:
            loose = loose_title(title)
            if loose:
                candidates = self.by_loose.get((ak, loose), [])

        chosen: dict | None = None
        method = "new"
        confidence = 0.5

        if mbid and mbid in self.by_mbid:
            chosen = next((c for c in candidates if c["id"] == self.by_mbid[mbid]), None)
            if chosen is None:
                chosen = self._get(self.by_mbid[mbid])
            method, confidence = "mbid", 0.98

        if chosen is None and candidates:
            if duration_s:
                ranked = sorted(
                    candidates,
                    key=lambda c: abs((c["duration_s"] or duration_s) - duration_s),
                )
                best = ranked[0]
                gap = abs((best["duration_s"] or duration_s) - duration_s)
                if gap <= 8:
                    chosen = best
                    method = "artist-title-duration"
                    confidence = 0.95 if gap <= 2 else 0.86
            else:
                chosen = candidates[0]
                method, confidence = "artist-title", 0.7

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if chosen is None:
            key = f"{ak}|{tk}|{int(round((duration_s or 0) / 3))}"
            track_id = _hash(("mbid:" + mbid) if (mbid and mbid not in self.by_mbid) else key)
            if self.conn.execute("SELECT 1 FROM tracks WHERE id=?", (track_id,)).fetchone():
                track_id = _hash(key + "|" + now)
            self.conn.execute(
                """INSERT INTO tracks
                   (id,title,artist,album,album_artist,duration_s,genre,mbid,
                    artist_key,title_key,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    track_id,
                    title,
                    artist,
                    album,
                    album_artist,
                    duration_s,
                    genre,
                    mbid,
                    ak,
                    tk,
                    now,
                    now,
                ),
            )
            row = self._get(track_id)
            self.by_name.setdefault((ak, tk), []).append(row)
            if mbid:
                self.by_mbid[mbid] = track_id
            return ResolvedTrack(track_id, method, confidence)

        # Fill gaps without overwriting better metadata from the other source.
        patch: dict[str, object] = {}
        if not chosen.get("album") and album:
            patch["album"] = album
        if not chosen.get("duration_s") and duration_s:
            patch["duration_s"] = duration_s
        if not chosen.get("genre") and genre:
            patch["genre"] = genre
        if not chosen.get("mbid") and mbid:
            patch["mbid"] = mbid
            self.by_mbid[mbid] = chosen["id"]
        if patch:
            patch["updated_at"] = now
            assignments = ", ".join(f"{key}=?" for key in patch)
            self.conn.execute(
                f"UPDATE tracks SET {assignments} WHERE id=?",
                (*patch.values(), chosen["id"]),
            )
            chosen.update(patch)
        return ResolvedTrack(chosen["id"], method, confidence)

    def _get(self, track_id: str) -> dict:
        row = self.conn.execute(
            "SELECT id,title,artist,album,duration_s,mbid,artist_key,title_key FROM tracks WHERE id=?",
            (track_id,),
        ).fetchone()
        return dict(row)
