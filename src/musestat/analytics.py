from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .config import Config
from .db import Database, parse_iso
from .normalize import local_parts

TOP_LIMIT = 120
RECENT_LIMIT = 40


@dataclass(frozen=True)
class Range:
    key: str
    label: str
    start_day: date
    end_day: date
    is_all: bool = False
    is_year: bool = False
    year: int | None = None

    @property
    def start_utc(self) -> datetime:
        return datetime.combine(self.start_day, datetime.min.time(), tzinfo=timezone.utc)

    @property
    def end_utc(self) -> datetime:
        return datetime.combine(self.end_day + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)


def _tz(cfg: Config) -> ZoneInfo:
    try:
        return ZoneInfo(cfg.timezone)
    except Exception:
        return ZoneInfo("UTC")


def resolve_range(cfg: Config, key: str, *, from_day: str | None = None, to_day: str | None = None) -> Range:
    tz = _tz(cfg)
    today = datetime.now(tz).date()
    key = (key or "all").strip()
    if key.startswith("year:"):
        year = int(key.split(":", 1)[1])
        return Range(key, str(year), date(year, 1, 1), date(year, 12, 31), is_year=True, year=year)
    if key == "7d":
        return Range(key, "Last 7 days", today - timedelta(days=6), today)
    if key == "30d":
        return Range(key, "Last 30 days", today - timedelta(days=29), today)
    if key == "ytd":
        return Range(key, "This year", date(today.year, 1, 1), today, is_year=True, year=today.year)
    if key == "custom" and from_day:
        start = date.fromisoformat(from_day)
        end = date.fromisoformat(to_day) if to_day else today
        if end < start:
            start, end = end, start
        return Range("custom", f"{start:%d %b} – {end:%d %b %Y}", start, end)
    # all: computed from the data by the caller; provisional wide bounds
    return Range("all", "All time", date(2000, 1, 1), today, is_all=True)


def _play_rows(conn, rng: Range, source: str, tz: ZoneInfo) -> list[dict]:
    start = (
        datetime.combine(rng.start_day, datetime.min.time(), tzinfo=tz)
        .astimezone(timezone.utc)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    end = (
        datetime.combine(rng.end_day + timedelta(days=1), datetime.min.time(), tzinfo=tz)
        .astimezone(timezone.utc)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    source_sql = "" if source == "all" else " AND p.source=?"
    params: list[Any] = [start, end]
    if source != "all":
        params.append(source)
    rows = conn.execute(
        f"""SELECT p.source,p.source_id,p.played_at,p.confidence,p.occurrence,
                   p.duration_s AS play_duration,
                   t.id AS track_id,t.title,t.artist,t.album AS track_album,
                   t.genre AS track_genre,t.duration_s AS track_duration,
                   st.album AS source_album,st.genre AS source_genre,
                   st.duration_s AS source_duration,st.skip_count
            FROM plays p
            JOIN tracks t ON t.id=p.track_id
            LEFT JOIN source_tracks st ON st.source=p.source AND st.source_id=p.source_id
            WHERE p.played_at>=? AND p.played_at<?{source_sql}
            ORDER BY p.played_at""",
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def _legacy_rows(conn, source: str) -> list[dict]:
    source_sql = "" if source == "all" else " AND l.source=?"
    params = [] if source == "all" else [source]
    rows = conn.execute(
        f"""SELECT l.source,l.source_id,l.count,l.last_played,
                   t.id AS track_id,t.title,t.artist,t.album AS track_album,
                   t.genre AS track_genre,t.duration_s AS track_duration,
                   st.album AS source_album,st.genre AS source_genre
            FROM legacy_plays l
            JOIN tracks t ON t.id=l.track_id
            LEFT JOIN source_tracks st ON st.source=l.source AND st.source_id=l.source_id
            WHERE 1=1{source_sql}""",
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def _source_coverage(conn, source: str) -> dict:
    where = "" if source == "all" else " WHERE source=?"
    params = [] if source == "all" else [source]
    row = conn.execute(
        f"""SELECT COUNT(*) AS plays, MIN(played_at) AS first, MAX(played_at) AS last
            FROM plays{where}""",
        params,
    ).fetchone()
    legacy = conn.execute(
        f"SELECT COALESCE(SUM(count),0) AS n FROM legacy_plays{where.replace('source','source') if where else ''}",
        params,
    ).fetchone()
    return {
        "plays": int(row["plays"] or 0),
        "first": row["first"],
        "last": row["last"],
        "legacy": int(legacy["n"] or 0),
    }


def build_dashboard(
    cfg: Config,
    db: Database,
    *,
    range_key: str = "all",
    source: str = "all",
    from_day: str | None = None,
    to_day: str | None = None,
    public: bool = False,
) -> dict:
    conn = db.connect()
    configured = cfg.resolved_sources()
    configured_ids = [spec.id for spec in configured]
    if source != "all" and source not in configured_ids:
        source = "all"
    rng = resolve_range(cfg, range_key, from_day=from_day, to_day=to_day)
    tz = _tz(cfg)

    if rng.is_all:
        bounds = conn.execute(
            "SELECT MIN(played_at) AS a, MAX(played_at) AS b FROM plays"
            + ("" if source == "all" else " WHERE source=?")
            ,
            () if source == "all" else (source,),
        ).fetchone()
        if bounds and bounds["a"]:
            first = parse_iso(bounds["a"]).astimezone(tz).date()
            last = parse_iso(bounds["b"]).astimezone(tz).date()
            rng = Range("all", "All time", first, max(last, first), is_all=True)
        else:
            rng = Range("all", "All time", date.today(), date.today(), is_all=True)

    rows = _play_rows(conn, rng, source, tz)
    legacy_rows = _legacy_rows(conn, source) if rng.is_all else []

    plays_total = len(rows)
    legacy_total = sum(int(r["count"]) for r in legacy_rows)
    row_sources = {row["source"] for row in rows} | {row["source"] for row in legacy_rows}
    source_ids = list(dict.fromkeys(configured_ids + sorted(row_sources)))
    empty_counts = {sid: 0 for sid in source_ids}
    source_breakdown = dict(empty_counts)
    for row in rows:
        source_breakdown[row["source"]] = source_breakdown.get(row["source"], 0) + 1

    daily: dict[str, dict[str, int]] = {}
    weekly: dict[str, dict[str, int]] = {}
    monthly: dict[str, dict[str, int]] = {}
    years: dict[str, dict[str, Any]] = {}
    heatmap = [[0] * 24 for _ in range(7)]
    hours = [0] * 24
    weekdays = [0] * 7
    tracks: dict[str, dict] = {}
    artists: dict[str, dict] = {}
    albums: dict[str, dict] = {}
    genres: dict[str, dict] = {}
    listening_seconds = 0.0
    unknown_duration = 0
    ambiguous = 0

    for row in rows:
        played = parse_iso(row["played_at"])
        day, year, weekday, hour = local_parts(played, cfg.timezone)
        confidence = row["confidence"]
        ambiguous += confidence == "ambiguous"
        hours[hour] += 1
        weekdays[weekday] += 1
        if confidence != "ambiguous":
            heatmap[weekday][hour] += 1

        for bucket, key in (
            (daily, day),
            (weekly, (played.astimezone(tz).date() - timedelta(days=played.astimezone(tz).weekday())).isoformat()),
            (monthly, day[:7]),
        ):
            entry = bucket.setdefault(key, {**empty_counts, "total": 0})
            entry[row["source"]] = entry.get(row["source"], 0) + 1
            entry["total"] += 1
        year_entry = years.setdefault(str(year), {"plays": 0, "_tracks": {}, "_artists": {}, "_albums": {}})
        year_entry["plays"] += 1
        year_entry["_tracks"][row["track_id"]] = year_entry["_tracks"].get(row["track_id"], 0) + 1
        year_entry["_artists"][row["artist"]] = year_entry["_artists"].get(row["artist"], 0) + 1
        album = row["source_album"] or row["track_album"] or "Unknown album"
        year_entry["_albums"][album] = year_entry["_albums"].get(album, 0) + 1

        duration = row["play_duration"] or row["source_duration"] or row["track_duration"]
        if duration and duration > 0:
            listening_seconds += float(duration)
        else:
            unknown_duration += 1

        tid = row["track_id"]
        t = tracks.setdefault(
            tid,
            {
                "id": tid,
                "title": row["title"],
                "artist": row["artist"],
                "album": album,
                "genre": row["source_genre"] or row["track_genre"] or "",
                "duration_s": duration,
                "plays": 0,
                "legacy": 0,
                "by_source": {**empty_counts},
                "first_played": row["played_at"],
                "last_played": row["played_at"],
            },
        )
        t["plays"] += 1
        t["by_source"][row["source"]] = t["by_source"].get(row["source"], 0) + 1
        t["last_played"] = row["played_at"]
        if not t["album"]:
            t["album"] = album

        _bump(artists, row["artist"], row["source"], album=album)
        _bump(albums, album, row["source"], artist=row["artist"])
        if row["source_genre"] or row["track_genre"]:
            _bump(genres, row["source_genre"] or row["track_genre"], row["source"])

    # Legacy counts are undated; they only join the all-time rankings.
    legacy_track_counts: dict[str, int] = {}
    legacy_artist_counts: dict[str, int] = {}
    legacy_album_counts: dict[str, int] = {}
    legacy_genre_counts: dict[str, int] = {}
    for row in legacy_rows:
        n = int(row["count"])
        tid = row["track_id"]
        legacy_track_counts[tid] = legacy_track_counts.get(tid, 0) + n
        album = row["source_album"] or row["track_album"] or "Unknown album"
        if tid not in tracks:
            tracks[tid] = {
                "id": tid,
                "title": row["title"],
                "artist": row["artist"],
                "album": album,
                "genre": row["track_genre"] or "",
                "duration_s": row["track_duration"],
                "plays": 0,
                "legacy": 0,
                "by_source": {**empty_counts},
                "first_played": None,
                "last_played": row["last_played"],
            }
        tracks[tid]["legacy"] += n
        _bump_legacy(artists, row["artist"], n)
        _bump_legacy(albums, album, n)
        if row["track_genre"]:
            _bump_legacy(genres, row["track_genre"], n)
        legacy_album_counts[album] = legacy_album_counts.get(album, 0) + n
        legacy_artist_counts[row["artist"]] = legacy_artist_counts.get(row["artist"], 0) + n
        legacy_genre_counts[row["track_genre"] or "Unknown"] = legacy_genre_counts.get(row["track_genre"] or "Unknown", 0) + n

    # Fill calendar gaps so charts read as time, not just events.
    fill_days = (rng.end_day - rng.start_day).days + 1
    if fill_days <= 800:
        daily_series = []
        cursor = rng.start_day
        while cursor <= rng.end_day:
            key = cursor.isoformat()
            counts = daily.get(key, {**empty_counts, "total": 0})
            daily_series.append({"date": key, "counts": {sid: counts.get(sid, 0) for sid in source_ids}, "total": counts.get("total", 0)})
            cursor += timedelta(days=1)
    else:
        daily_series = [
            {"date": key, "counts": {sid: counts.get(sid, 0) for sid in source_ids}, "total": counts.get("total", 0)}
            for key, counts in sorted(daily.items())
        ]

    weekly_series = []
    cursor = rng.start_day - timedelta(days=rng.start_day.weekday())
    last_week = rng.end_day - timedelta(days=rng.end_day.weekday())
    while cursor <= last_week:
        key = cursor.isoformat()
        counts = weekly.get(key, {**empty_counts, "total": 0})
        weekly_series.append({"date": key, "counts": {sid: counts.get(sid, 0) for sid in source_ids}, "total": counts.get("total", 0)})
        cursor += timedelta(days=7)

    monthly_series = []
    cursor = date(rng.start_day.year, rng.start_day.month, 1)
    last_month = date(rng.end_day.year, rng.end_day.month, 1)
    while cursor <= last_month:
        key = cursor.strftime("%Y-%m")
        counts = monthly.get(key, {**empty_counts, "total": 0})
        monthly_series.append({"month": key, "counts": {sid: counts.get(sid, 0) for sid in source_ids}, "total": counts.get("total", 0)})
        cursor = date(cursor.year + (cursor.month == 12), (cursor.month % 12) + 1, 1)

    streak_days = sorted(daily.keys())
    longest = current = 0
    previous: date | None = None
    for day in streak_days:
        d = date.fromisoformat(day)
        if previous and (d - previous).days == 1:
            current += 1
        else:
            current = 1
        longest = max(longest, current)
        previous = d
    current_streak = 0
    probe = datetime.now(tz).date()
    while probe.isoformat() in daily:
        current_streak += 1
        probe -= timedelta(days=1)
    if current_streak == 0:
        # For historical ranges, report the streak ending on the last played day.
        last = date.fromisoformat(streak_days[-1]) if streak_days else None
        while last and last.isoformat() in daily:
            current_streak += 1
            last -= timedelta(days=1)

    busiest = max(daily_series, key=lambda x: x["total"], default=None)
    busiest_day = None
    if busiest and busiest["total"] > 0:
        busiest_day = {"date": busiest["date"], "plays": busiest["total"]}

    top_tracks = sorted(
        tracks.values(),
        key=lambda t: (t["plays"] + t["legacy"], t["plays"]),
        reverse=True,
    )[:TOP_LIMIT]
    top_artists = _top_list(artists, TOP_LIMIT)
    top_albums = _top_list(albums, TOP_LIMIT)
    top_genres = _top_list(genres, 20)

    years_out = []
    for year, data in sorted(years.items(), reverse=True):
        top_artist = max(data["_artists"], key=data["_artists"].get) if data["_artists"] else ""
        top_track_id = max(data["_tracks"], key=data["_tracks"].get) if data["_tracks"] else ""
        years_out.append(
            {
                "year": int(year),
                "plays": data["plays"],
                "top_artist": top_artist,
                "top_track": tracks.get(top_track_id, {}).get("title", ""),
                "top_album": max(data["_albums"], key=data["_albums"].get) if data["_albums"] else "",
            }
        )

    recent = []
    for row in rows[-RECENT_LIMIT:][::-1]:
        played = parse_iso(row["played_at"]).astimezone(tz)
        recent.append(
            {
                "at": played.strftime("%Y-%m-%dT%H:%M"),
                "day": played.strftime("%Y-%m-%d"),
                "time": played.strftime("%H:%M"),
                "title": row["title"],
                "artist": row["artist"],
                "album": row["source_album"] or row["track_album"] or "",
                "source": row["source"],
                "confidence": row["confidence"],
            }
        )

    summary = {
        "plays": plays_total,
        "legacy": legacy_total,
        "total_including_legacy": plays_total + legacy_total,
        "by_source": source_breakdown,
        "tracks": len(tracks),
        "artists": len(artists),
        "albums": len(albums),
        "genres": len(genres),
        "active_days": len(daily),
        "listening_seconds": round(listening_seconds),
        "unknown_duration_plays": unknown_duration,
        "ambiguous_plays": ambiguous,
        "longest_streak": longest,
        "current_streak": current_streak,
        "busiest_day": busiest_day,
        "average_per_active_day": round(plays_total / len(daily), 1) if daily else 0,
        "first_played": rows[0]["played_at"] if rows else None,
        "last_played": rows[-1]["played_at"] if rows else None,
    }

    spec_map = {spec.id: spec for spec in configured}
    sources = []
    for key in source_ids:
        if source not in ("all", key):
            continue
        spec = spec_map.get(key)
        stats = _source_coverage(conn, key)
        last_run = conn.execute(
            "SELECT status,finished_at,message,plays_added FROM sync_runs WHERE source=? ORDER BY id DESC LIMIT 1",
            (key,),
        ).fetchone()
        sources.append(
            {
                "id": key,
                "label": spec.label if spec else key,
                "color": spec.color if spec else "#96968f",
                "plays": source_breakdown.get(key, 0),
                "legacy": stats["legacy"] if rng.is_all else 0,
                "share": round(100 * source_breakdown.get(key, 0) / plays_total, 1) if plays_total else 0,
                "first": stats["first"],
                "last": stats["last"],
                "last_sync": last_run["finished_at"] if last_run else None,
                "status": last_run["status"] if last_run else "never",
                "message": last_run["message"] if last_run else "",
            }
        )

    return {
        "meta": {
            "version": 1,
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timezone": cfg.timezone,
            "range": {
                "key": rng.key,
                "label": rng.label,
                "start": rng.start_day.isoformat(),
                "end": rng.end_day.isoformat(),
                "is_all": rng.is_all,
            },
            "coverage": {
                "start": summary["first_played"],
                "end": summary["last_played"],
            },
            "sources": [
                {"id": spec.id, "label": spec.label, "color": spec.color}
                for spec in configured
            ],
        },
        "summary": summary,
        "sources": sources,
        "series": {
            "daily": daily_series,
            "weekly": weekly_series,
            "monthly": monthly_series,
            "hourly": hours,
            "weekday": weekdays,
        },
        "heatmap": {"max": max((max(row) for row in heatmap), default=0), "cells": heatmap},
        "top": {
            "tracks": top_tracks,
            "artists": top_artists,
            "albums": top_albums,
            "genres": top_genres,
        },
        "recent": recent,
        "years": years_out,
    }


def _bump(bucket: dict, key: str, source: str, **extra: Any) -> None:
    entry = bucket.setdefault(
        key or "Unknown",
        {"name": key or "Unknown", "plays": 0, "by_source": {}, "legacy": 0, **extra},
    )
    entry["plays"] += 1
    entry["by_source"][source] = entry["by_source"].get(source, 0) + 1


def _bump_legacy(bucket: dict, key: str, n: int) -> None:
    entry = bucket.setdefault(
        key or "Unknown",
        {"name": key or "Unknown", "plays": 0, "by_source": {}, "legacy": 0},
    )
    entry["plays"] += n
    entry["legacy"] += n


def _top_list(bucket: dict, limit: int) -> list[dict]:
    return sorted(bucket.values(), key=lambda x: (x["plays"], x.get("legacy", 0)), reverse=True)[:limit]


def build_wrapped(cfg: Config, db: Database, year: int, *, source: str = "all", public: bool = False) -> dict:
    dash = build_dashboard(cfg, db, range_key=f"year:{year}", source=source, public=public)
    rng = resolve_range(cfg, f"year:{year}")
    conn = db.connect()
    tz = _tz(cfg)
    monthly = dash["series"]["monthly"]
    summary = dash["summary"]
    top = dash["top"]
    # New artists in the year: earliest recorded play falls inside the year.
    earliest = conn.execute(
        """SELECT t.artist AS artist, MIN(p.played_at) AS first
           FROM plays p JOIN tracks t ON t.id=p.track_id
           GROUP BY t.artist"""
    ).fetchall()
    new_artists = sorted(
        [r["artist"] for r in earliest if r["first"] and parse_iso(r["first"]).astimezone(tz).year == year]
    )
    traits = []
    if summary["plays"]:
        night = sum(dash["series"]["hourly"][22:] + dash["series"]["hourly"][:4])
        night_share = night / summary["plays"]
        if night_share >= 0.25:
            traits.append({"label": "Night listener", "evidence": f"{round(night_share * 100)}% of plays after 10pm"})
        weekend = dash["series"]["weekday"][5] + dash["series"]["weekday"][6]
        weekend_share = weekend / summary["plays"]
        if weekend_share >= 0.35:
            traits.append({"label": "Weekend listener", "evidence": f"{round(weekend_share * 100)}% of plays on weekends"})
        if top["albums"]:
            album_share = top["albums"][0]["plays"] / summary["plays"]
            if album_share >= 0.12:
                traits.append({"label": "Album loyalist", "evidence": f"{round(album_share * 100)}% of plays on one album"})
        diversity = summary["tracks"] / summary["plays"]
        if diversity >= 0.7:
            traits.append({"label": "Deep diver", "evidence": f"{summary['tracks']} tracks across {summary['plays']} plays"})
        if dash["sources"]:
            top_source = max(dash["sources"], key=lambda s: s["plays"])
            traits.append({"label": f"{top_source['label']} first", "evidence": f"{top_source['share']}% of plays from {top_source['label']}"})
    previous = None
    if year > 2000:
        try:
            prev = build_dashboard(cfg, db, range_key=f"year:{year - 1}", source=source, public=public)
            if prev["summary"]["plays"] or prev["summary"]["legacy"]:
                previous = {
                    "year": year - 1,
                    "plays": prev["summary"]["plays"],
                    "top_artist": prev["top"]["artists"][0]["name"] if prev["top"]["artists"] else "",
                    "change_pct": round(
                        100 * (summary["plays"] - prev["summary"]["plays"]) / prev["summary"]["plays"], 1
                    )
                    if prev["summary"]["plays"]
                    else None,
                }
        except Exception:
            previous = None
    return {
        "meta": dash["meta"],
        "year": year,
        "summary": summary,
        "sources": dash["sources"],
        "top": top,
        "monthly": monthly,
        "busiest_day": summary["busiest_day"],
        "longest_streak": summary["longest_streak"],
        "new_artists": new_artists[:40],
        "new_artist_count": len(new_artists),
        "traits": traits,
        "previous": previous,
    }


def played_track_counts(cfg: Config, db: Database, range_key: str, source: str = "all") -> dict[str, int]:
    """Play counts per canonical track for the comparison tool."""
    conn = db.connect()
    tz = _tz(cfg)
    rng = resolve_range(cfg, range_key)
    if rng.is_all:
        rng = Range("all", "All time", date(2000, 1, 1), datetime.now(tz).date(), is_all=True)
    counts: dict[str, int] = {}
    for row in _play_rows(conn, rng, source, tz):
        counts[row["track_id"]] = counts.get(row["track_id"], 0) + 1
    return counts


def range_options(cfg: Config, db: Database) -> list[dict]:
    conn = db.connect()
    tz = _tz(cfg)
    today = datetime.now(tz).date()
    years = [
        int(parse_iso(r["played_at"]).astimezone(tz).year)
        for r in conn.execute("SELECT DISTINCT played_at FROM plays")
    ]
    years = sorted(set(years), reverse=True)
    options = [
        {"key": "7d", "label": "7 days"},
        {"key": "30d", "label": "30 days"},
        {"key": "ytd", "label": "This year"},
    ]
    if today.year not in years:
        years.insert(0, today.year)
    for year in years:
        options.append({"key": f"year:{year}", "label": str(year)})
    options.append({"key": "all", "label": "All time"})
    return options
