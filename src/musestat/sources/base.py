from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class SourceTrack:
    source: str
    source_id: str
    title: str
    artist: str
    album: str | None = None
    album_artist: str | None = None
    duration_s: float | None = None
    genre: str | None = None
    mbid: str | None = None
    path: str | None = None
    play_count: int = 0
    skip_count: int | None = None
    last_played: datetime | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class SourcePlay:
    source: str
    source_id: str
    played_at: datetime
    occurrence: int
    confidence: str
    duration_s: float | None = None


@dataclass
class SyncResult:
    source: str
    ok: bool
    tracks: int = 0
    plays_added: int = 0
    legacy_added: int = 0
    message: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "ok": self.ok,
            "tracks": self.tracks,
            "plays_added": self.plays_added,
            "legacy_added": self.legacy_added,
            "message": self.message,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }
