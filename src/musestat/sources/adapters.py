from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from ..config import Config, MusicBeeConfig, NavidromeConfig, SourceSpec
from ..db import Database
from ..identity import IdentityResolver
from ..normalize import artist_key, title_key
from ..sources.musicbee import MusicBeeClient, MusicBeeError
from ..sources.navidrome import NavidromeError, NavidromeSource
from .base import SourcePlay, SourceTrack, SyncResult
from . import store


class SourceAdapter:
    type = "base"
    label = "Source"

    def __init__(self, spec: SourceSpec, cfg: Config):
        self.spec = spec
        self.cfg = cfg
        self.source_id = spec.id
        self.label = spec.label or spec.id
        self.options = spec.options or {}

    def option(self, key: str, default=None):
        value = self.options.get(key, default)
        return default if value == "" else value

    def doctor(self) -> dict:
        return {"ok": True, "detail": "configured"}

    def sync(self, db: Database, conn: sqlite3.Connection, result: SyncResult) -> None:
        raise NotImplementedError


class MBXHubAdapter(SourceAdapter):
    type = "mbxhub"
    label = "MusicBee"

    def _client(self) -> MusicBeeClient:
        config = MusicBeeConfig(
            base_url=str(self.option("base_url", self.cfg.musicbee.base_url)),
            recent_days=int(self.option("recent_days", self.cfg.musicbee.recent_days)),
        )
        return MusicBeeClient(config, self.cfg.timezone)

    def doctor(self) -> dict:
        client = self._client()
        if not client.ping():
            return {"ok": False, "detail": f"unreachable at {client.config.base_url}"}
        rows = client.recent(7)
        return {"ok": True, "detail": f"{len(rows)} recent tracks"}

    def sync(self, db: Database, conn: sqlite3.Connection, result: SyncResult) -> None:
        client = self._client()
        rows = client.source_tracks()
        resolver = IdentityResolver(db)
        now = datetime.now(timezone.utc)
        with conn:
            for row in rows:
                track = SourceTrack(
                    source=self.source_id,
                    source_id=row["source_id"],
                    title=row["title"],
                    artist=row["artist"],
                    album=row["album"],
                    album_artist=row["album_artist"],
                    duration_s=row["duration_s"],
                    genre=row["genre"],
                    mbid=row["mbid"],
                    path=row["path"],
                    play_count=int(row["play_count"] or 0),
                    skip_count=row.get("skip_count"),
                    last_played=row["last_played"],
                    raw={"url": row["source_id"], "playCount": row["play_count"]},
                )
                track_id, existing = store.ensure_source_track(conn, resolver, track)
                if not existing:
                    legacy = track.play_count
                    if track.play_count > 0 and track.last_played:
                        legacy = max(0, track.play_count - 1)
                        result.plays_added += store.add_group(
                            conn,
                            track_id,
                            self.source_id,
                            track.source_id,
                            track.last_played,
                            1,
                            confidence="minute",
                            duration_s=track.duration_s,
                        )
                    result.legacy_added += store.upsert_legacy(conn, track, track_id, legacy)
                    continue

                previous = int(existing["play_count"] or 0)
                delta = track.play_count - previous
                if delta > 0:
                    played_at = track.last_played or now
                    base = store.existing_play_count(
                        conn,
                        SourcePlay(self.source_id, track.source_id, played_at, 0, "minute"),
                    )
                    result.plays_added += store.add_group(
                        conn,
                        track_id,
                        self.source_id,
                        track.source_id,
                        played_at,
                        base + delta,
                        confidence="minute" if track.last_played else "batch",
                        duration_s=track.duration_s,
                    )
                elif delta < 0:
                    result.message = (
                        f"{abs(delta)} play(s) disappeared from {self.label}; "
                        "history was kept and the baseline was reset."
                    )
            result.tracks = len(rows)


class NavidromeDBAdapter(SourceAdapter):
    type = "navidrome_db"
    label = "Navidrome"

    def _source(self) -> NavidromeSource:
        config = NavidromeConfig(
            db_path=str(self.option("db_path", self.cfg.navidrome.db_path)),
            user=str(self.option("user", self.cfg.navidrome.user)),
        )
        return NavidromeSource(config)

    def doctor(self) -> dict:
        try:
            source = self._source()
            user_id, user = source.resolve_user()
            with source.connect() as conn:
                count = conn.execute(
                    "SELECT COUNT(*) AS n FROM scrobbles WHERE user_id=?", (user_id,)
                ).fetchone()["n"]
                schema = conn.execute("SELECT MAX(id) AS v FROM goose_db_version").fetchone()["v"]
            return {"ok": True, "detail": f"{user}: {count} plays, schema {schema}"}
        except NavidromeError as exc:
            return {"ok": False, "detail": str(exc)}

    def sync(self, db: Database, conn: sqlite3.Connection, result: SyncResult) -> None:
        source = self._source()
        resolver = IdentityResolver(db)
        rows = source.tracks()
        with conn:
            for row in rows:
                track = SourceTrack(
                    source=self.source_id,
                    source_id=row["source_id"],
                    title=row["title"],
                    artist=row["artist"],
                    album=row["album"],
                    album_artist=row["album_artist"],
                    duration_s=row["duration_s"],
                    genre=row["genre"],
                    mbid=row["mbid"],
                    path=row["path"],
                    play_count=0,
                )
                store.ensure_source_track(conn, resolver, track)
            result.tracks = len(rows)
            track_ids = store.track_ids_for_source(conn, self.source_id)
            for source_id, timestamp, occurrences in source.play_groups():
                played_at = datetime.fromtimestamp(timestamp, timezone.utc)
                track_id = track_ids.get(source_id)
                if not track_id:
                    continue
                result.plays_added += store.add_group(
                    conn,
                    track_id,
                    self.source_id,
                    source_id,
                    played_at,
                    occurrences,
                    confidence="exact",
                    duration_s=store.duration_for_source_track(conn, self.source_id, source_id),
                )


def _parse_when(value: str, tz_name: str) -> datetime:
    value = str(value).strip()
    if value.isdigit():
        return datetime.fromtimestamp(int(value), timezone.utc)
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid timestamp: {value}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(tz_name))
    return dt.astimezone(timezone.utc)


def _stable_id(prefix: str, *values: object) -> str:
    digest = hashlib.sha1("|".join(str(value or "") for value in values).encode("utf-8")).hexdigest()
    return f"{prefix}:{digest[:20]}"


class CsvAdapter(SourceAdapter):
    type = "csv"
    label = "CSV import"

    def _path(self) -> Path:
        raw = str(self.option("path", ""))
        if not raw:
            raise ValueError("csv source needs options.path")
        return Path(raw).expanduser()

    def doctor(self) -> dict:
        try:
            path = self._path()
            if not path.is_file():
                return {"ok": False, "detail": f"file not found: {path}"}
            with path.open("r", encoding=str(self.option("encoding", "utf-8-sig")), newline=""):
                count = max(0, sum(1 for _ in range(2)))
            return {"ok": True, "detail": f"{path.name} ({count} lines previewed)"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "detail": str(exc)}

    def sync(self, db: Database, conn: sqlite3.Connection, result: SyncResult) -> None:
        path = self._path()
        if not path.is_file():
            raise ValueError(f"CSV file not found: {path}")
        delimiter = str(self.option("delimiter", ","))
        encoding = str(self.option("encoding", "utf-8-sig"))
        tracks: dict[str, SourceTrack] = {}
        groups: dict[tuple[str, datetime], int] = defaultdict(int)
        with path.open("r", encoding=encoding, newline="") as fh:
            reader = csv.DictReader(fh, delimiter=delimiter)
            if not reader.fieldnames:
                raise ValueError("CSV has no header row")
            for raw in reader:
                row = {(key or "").strip().lower().replace(" ", "_"): (value or "").strip() for key, value in raw.items()}
                title = row.get("title") or row.get("track") or row.get("name")
                artist = row.get("artist") or row.get("artist_name")
                played_at = row.get("played_at") or row.get("timestamp") or row.get("date")
                if not title or not artist or not played_at:
                    continue
                duration = row.get("duration_s") or row.get("duration")
                try:
                    duration_s = float(duration) if duration else None
                except ValueError:
                    duration_s = None
                source_id = row.get("source_id") or _stable_id(
                    "csv", artist_key(artist), title_key(title), row.get("album"), duration_s
                )
                track = SourceTrack(
                    source=self.source_id,
                    source_id=source_id,
                    title=title,
                    artist=artist,
                    album=row.get("album"),
                    album_artist=row.get("album_artist") or artist,
                    duration_s=duration_s,
                    genre=row.get("genre"),
                    mbid=row.get("mbid") or row.get("recording_mbid"),
                    path=row.get("path"),
                    raw=row,
                )
                tracks.setdefault(source_id, track)
                groups[(source_id, _parse_when(played_at, self.cfg.timezone))] += 1
        resolver = IdentityResolver(db)
        with conn:
            for source_id, track in tracks.items():
                store.ensure_source_track(conn, resolver, track)
            result.tracks = len(tracks)
            track_ids = {source_id: track_id for source_id, track_id in store.track_ids_for_source(conn, self.source_id).items() if source_id in tracks}
            for (source_id, played_at), occurrences in groups.items():
                track_id = track_ids.get(source_id)
                if not track_id:
                    continue
                result.plays_added += store.add_group(
                    conn,
                    track_id,
                    self.source_id,
                    source_id,
                    played_at,
                    occurrences,
                    confidence="exact",
                    duration_s=tracks[source_id].duration_s,
                )


def _http_json(url: str, token: str | None = None, timeout: float = 30.0) -> dict:
    headers = {"Accept": "application/json", "User-Agent": "MuseStat/1.0"}
    if token:
        headers["Authorization"] = f"Token {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ValueError("profile or resource not found") from exc
        if exc.code == 429:
            raise ValueError("provider rate limit reached; try again later") from exc
        raise ValueError(f"provider returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ValueError("could not reach provider") from exc


class ListenBrainzAdapter(SourceAdapter):
    type = "listenbrainz"
    label = "ListenBrainz"

    def _user(self) -> str:
        user = str(self.option("user", ""))
        if not user:
            raise ValueError("listenbrainz source needs options.user")
        return user

    def doctor(self) -> dict:
        try:
            user = self._user()
            data = _http_json(
                f"https://api.listenbrainz.org/1/user/{urllib.parse.quote(user)}/listens?count=1"
            )
            count = len(data.get("payload", {}).get("listens", []))
            return {"ok": True, "detail": f"{user}: {count} recent listen(s)"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "detail": str(exc)}

    def sync(self, db: Database, conn: sqlite3.Connection, result: SyncResult) -> None:
        user = self._user()
        token = str(self.option("token", "")) or None
        pages = max(1, int(self.option("max_pages", 10)))
        listens: list[dict] = []
        max_ts: int | None = None
        for page in range(pages):
            query = {"count": 100}
            if max_ts:
                query["max_ts"] = max_ts - 1
            url = (
                f"https://api.listenbrainz.org/1/user/{urllib.parse.quote(user)}/listens?"
                + urllib.parse.urlencode(query)
            )
            payload = _http_json(url, token).get("payload", {})
            batch = payload.get("listens") or []
            if not batch:
                break
            listens.extend(batch)
            oldest = min(int(item.get("listened_at") or 0) for item in batch)
            if not oldest or (max_ts and oldest >= max_ts):
                break
            max_ts = oldest
            if page + 1 < pages:
                time.sleep(1.0)
        tracks: dict[str, SourceTrack] = {}
        groups: dict[tuple[str, datetime], int] = defaultdict(int)
        for listen in listens:
            meta = listen.get("track_metadata") or {}
            additional = meta.get("additional_info") or {}
            title = meta.get("track_name") or ""
            artist = meta.get("artist_name") or ""
            album = meta.get("release_name") or ""
            mbid = additional.get("recording_mbid") or meta.get("recording_mbid") or ""
            if not title or not artist or not listen.get("listened_at"):
                continue
            source_id = f"lb:{mbid}" if mbid else _stable_id("lb", artist_key(artist), title_key(title), album)
            duration = additional.get("duration_ms") or meta.get("duration_ms")
            track = SourceTrack(
                source=self.source_id,
                source_id=source_id,
                title=title,
                artist=artist,
                album=album,
                album_artist=artist,
                duration_s=float(duration) / 1000 if duration else None,
                genre="",
                mbid=mbid,
                raw=listen,
            )
            tracks.setdefault(source_id, track)
            groups[(source_id, datetime.fromtimestamp(int(listen["listened_at"]), timezone.utc))] += 1
        resolver = IdentityResolver(db)
        with conn:
            for source_id, track in tracks.items():
                store.ensure_source_track(conn, resolver, track)
            result.tracks = len(tracks)
            track_ids = store.track_ids_for_source(conn, self.source_id)
            for (source_id, played_at), occurrences in groups.items():
                track_id = track_ids.get(source_id)
                if not track_id:
                    continue
                result.plays_added += store.add_group(
                    conn,
                    track_id,
                    self.source_id,
                    source_id,
                    played_at,
                    occurrences,
                    confidence="exact",
                    duration_s=tracks[source_id].duration_s,
                )



class LastFmAdapter(SourceAdapter):
    type = "lastfm"
    label = "Last.fm"

    def _config(self) -> tuple[str, str]:
        user = str(self.option("user", ""))
        api_key = str(self.option("api_key", self.cfg.compare.lastfm_api_key))
        if not user or not api_key:
            raise ValueError("lastfm source needs options.user and options.api_key")
        return user, api_key

    def doctor(self) -> dict:
        try:
            user, _ = self._config()
            return {"ok": True, "detail": f"{user}: configured"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "detail": str(exc)}

    def sync(self, db: Database, conn: sqlite3.Connection, result: SyncResult) -> None:
        user, api_key = self._config()
        pages = max(1, int(self.option("pages", 10)))
        tracks: dict[str, SourceTrack] = {}
        groups: dict[tuple[str, datetime], int] = defaultdict(int)
        for page in range(1, pages + 1):
            url = "https://ws.audioscrobbler.com/2.0/?" + urllib.parse.urlencode(
                {
                    "method": "user.getRecentTracks",
                    "user": user,
                    "api_key": api_key,
                    "format": "json",
                    "limit": 200,
                    "page": page,
                }
            )
            data = _http_json(url)
            batch = data.get("recenttracks", {}).get("track", [])
            if isinstance(batch, dict):
                batch = [batch]
            if not batch:
                break
            for item in batch:
                if (item.get("@attr") or {}).get("nowplaying"):
                    continue
                date = item.get("date") or {}
                if not date.get("uts"):
                    continue
                artist = item.get("artist", {})
                artist_name = artist.get("#text") if isinstance(artist, dict) else str(artist)
                album = item.get("album", {})
                album_name = album.get("#text") if isinstance(album, dict) else str(album)
                title = item.get("name") or ""
                if not title or not artist_name:
                    continue
                mbid = item.get("mbid") or ""
                source_id = f"lfm:{mbid}" if mbid else _stable_id("lfm", artist_key(artist_name), title_key(title), album_name)
                track = SourceTrack(
                    source=self.source_id,
                    source_id=source_id,
                    title=title,
                    artist=artist_name,
                    album=album_name,
                    album_artist=artist_name,
                    genre="",
                    mbid=mbid,
                    raw=item,
                )
                tracks.setdefault(source_id, track)
                groups[(source_id, datetime.fromtimestamp(int(date["uts"]), timezone.utc))] += 1
            if len(batch) < 200:
                break
            time.sleep(0.3)
        resolver = IdentityResolver(db)
        with conn:
            for source_id, track in tracks.items():
                store.ensure_source_track(conn, resolver, track)
            result.tracks = len(tracks)
            track_ids = store.track_ids_for_source(conn, self.source_id)
            for (source_id, played_at), occurrences in groups.items():
                track_id = track_ids.get(source_id)
                if not track_id:
                    continue
                result.plays_added += store.add_group(
                    conn,
                    track_id,
                    self.source_id,
                    source_id,
                    played_at,
                    occurrences,
                    confidence="exact",
                    duration_s=tracks[source_id].duration_s,
                )


ADAPTERS: dict[str, type[SourceAdapter]] = {
    MBXHubAdapter.type: MBXHubAdapter,
    NavidromeDBAdapter.type: NavidromeDBAdapter,
    CsvAdapter.type: CsvAdapter,
    ListenBrainzAdapter.type: ListenBrainzAdapter,
    LastFmAdapter.type: LastFmAdapter,
}


def register_adapter(adapter: type[SourceAdapter]) -> type[SourceAdapter]:
    """Register a third-party adapter. Adapter classes set a unique `type`."""
    ADAPTERS[adapter.type] = adapter
    return adapter


def build_adapter(spec: SourceSpec, cfg: Config) -> SourceAdapter:
    adapter_type = spec.type or spec.id
    if adapter_type not in ADAPTERS:
        raise ValueError(
            f"unknown source type '{adapter_type}'. Available: {', '.join(sorted(ADAPTERS))}"
        )
    return ADAPTERS[adapter_type](spec, cfg)
