from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from ..config import MusicBeeConfig
from ..normalize import parse_minute_local


class MusicBeeError(RuntimeError):
    pass


class MusicBeeClient:
    """Minimal client for the MBXHub plugin's local REST API."""

    def __init__(self, config: MusicBeeConfig, tz_name: str, timeout: float = 20.0):
        self.config = config
        self.tz_name = tz_name
        self.timeout = timeout

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict:
        url = self.config.base_url.rstrip("/") + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                payload = json.load(response)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise MusicBeeError(
                f"MBXHub is not reachable at {self.config.base_url}. "
                "Start MusicBee with the MBXHub plugin enabled."
            ) from exc
        if not payload.get("success"):
            raise MusicBeeError(str(payload.get("error") or "MBXHub request failed"))
        return payload.get("data", {})

    def ping(self) -> bool:
        try:
            self._get("/ping")
            return True
        except MusicBeeError:
            return False

    def library(self) -> list[dict]:
        rows: list[dict] = []
        offset = 0
        while True:
            data = self._get("/library/files", {"limit": 500, "offset": offset, "sort": "alpha"})
            batch = data.get("tracks", [])
            rows.extend(batch)
            total = int(data.get("total", len(rows)))
            offset += len(batch)
            if not batch or offset >= total:
                break
        return rows

    def recent(self, days: int | None = None) -> dict[str, dict]:
        days = days or self.config.recent_days
        rows: dict[str, dict] = {}
        offset = 0
        while True:
            data = self._get(
                "/library/recent",
                {"limit": 200, "offset": offset, "days": max(1, min(365, days))},
            )
            batch = data.get("tracks", [])
            for row in batch:
                rows[row.get("url", "")] = row
            total = int(data.get("total", len(rows)))
            offset += len(batch)
            if not batch or offset >= total:
                break
        return rows

    def source_tracks(self) -> list[dict]:
        """Merge library metadata with per-track last-played values."""
        stats = self.recent()
        result = []
        for row in self.library():
            url = row.get("url") or ""
            stat = stats.get(url, {})
            merged = {**row, **{k: v for k, v in stat.items() if v not in (None, "")}}
            result.append(
                {
                    "source_id": url,
                    "title": merged.get("title") or "",
                    "artist": merged.get("artist") or merged.get("albumArtist") or "",
                    "album": merged.get("album") or "",
                    "album_artist": merged.get("albumArtist") or "",
                    "duration_s": _duration_s(merged.get("duration")),
                    "genre": merged.get("genre") or "",
                    "mbid": "",
                    "path": url,
                    "play_count": int(merged.get("playCount") or 0),
                    "skip_count": int(merged.get("skipCount") or 0),
                    "last_played": parse_minute_local(merged.get("lastPlayed"), self.tz_name),
                    "raw": merged,
                }
            )
        return result


def _duration_s(value: Any) -> float | None:
    try:
        ms = float(value)
    except (TypeError, ValueError):
        return None
    return round(ms / 1000.0, 2) if ms > 0 else None
