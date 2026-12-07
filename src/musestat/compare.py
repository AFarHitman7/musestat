from __future__ import annotations

import csv
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .analytics import build_dashboard, played_track_counts
from .config import Config
from .db import Database
from .normalize import artist_key, artist_variants, loose_title, text, title_key


class CompareError(RuntimeError):
    pass


@dataclass
class Entry:
    artist: str
    title: str


def _fetch_json(url: str, timeout: float = 20.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "MuseStat/1.0 (personal listening analytics)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise CompareError("That playlist or profile is private or does not exist.") from exc
        if exc.code == 429:
            raise CompareError("The provider rate-limited this request. Try again in a minute.") from exc
        raise CompareError(f"The provider returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise CompareError("Could not reach the provider. Check your connection.") from exc


_ARTIST_TITLE = re.compile(r"\s+[-\u2013\u2014]\s+")


def parse_track_list(value: str) -> list[Entry]:
    value = (value or "").strip()
    if not value:
        raise CompareError("Paste a playlist or upload a file with at least one track.")
    if value.lower().startswith("http://") or value.lower().startswith("https://"):
        raise CompareError("Use the URL field for links, or paste the track list itself.")
    entries: list[Entry] = []
    # CSV/TSV exports: look for an artist and title header.
    first_line = value.splitlines()[0] if value.splitlines() else ""
    if "," in first_line or "\t" in first_line:
        delimiter = "\t" if "\t" in first_line else ","
        try:
            reader = csv.reader(io.StringIO(value), delimiter=delimiter)
            rows = list(reader)
            header = [c.strip().lower() for c in rows[0]] if rows else []
            artist_col = next((i for i, c in enumerate(header) if c in ("artist", "artist name", "artist(s)")), None)
            title_col = next((i for i, c in enumerate(header) if c in ("title", "track", "track name", "song", "name")), None)
            if artist_col is not None and title_col is not None:
                for row in rows[1:]:
                    if len(row) > max(artist_col, title_col):
                        artist = row[artist_col].strip()
                        title = row[title_col].strip()
                        if title:
                            entries.append(Entry(artist, title))
                return _dedupe(entries)
        except csv.Error:
            pass
    for raw in value.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "\t" in line:
            parts = [p.strip() for p in line.split("\t") if p.strip()]
        elif " | " in line:
            parts = [p.strip() for p in line.split(" | ") if p.strip()]
        else:
            parts = _ARTIST_TITLE.split(line, maxsplit=1)
        if len(parts) >= 2:
            entries.append(Entry(parts[0], parts[1]))
        else:
            entries.append(Entry("", parts[0]))
    return _dedupe(entries)


def _dedupe(entries: list[Entry]) -> list[Entry]:
    seen: set[tuple[str, str]] = set()
    out = []
    for entry in entries:
        key = (artist_key(entry.artist), title_key(entry.title))
        if key in seen:
            continue
        seen.add(key)
        out.append(entry)
    if not out:
        raise CompareError("No tracks were found in that list.")
    if len(out) > 2000:
        raise CompareError("That playlist is too large. Try 2000 tracks or fewer.")
    return out


def match_playlist(
    cfg: Config, db: Database, entries: list[Entry], *, range_key: str = "all", source: str = "all"
) -> dict:
    conn = db.connect()
    tracks = conn.execute("SELECT id,title,artist,duration_s FROM tracks").fetchall()
    by_name: dict[tuple[str, str], list[dict]] = {}
    by_title: dict[str, list[dict]] = {}
    by_loose: dict[tuple[str, str], list[dict]] = {}
    by_loose_title: dict[str, list[dict]] = {}
    for row in tracks:
        rec = dict(row)
        for artist in artist_variants(row["artist"]):
            by_name.setdefault((artist, title_key(row["title"])), []).append(rec)
            by_loose.setdefault((artist, loose_title(row["title"])), []).append(rec)
        by_title.setdefault(title_key(row["title"]), []).append(rec)
        by_loose_title.setdefault(loose_title(row["title"]), []).append(rec)

    played = played_track_counts(cfg, db, range_key or "all", source)

    resolved: list[dict] = []
    unmatched: list[dict] = []
    for entry in entries:
        candidates: list[dict] = []
        for artist in artist_variants(entry.artist):
            candidates = by_name.get((artist, title_key(entry.title)), [])
            if not candidates:
                loose = loose_title(entry.title)
                if loose:
                    candidates = by_loose.get((artist, loose), [])
            if candidates:
                break
        if not candidates and not entry.artist:
            candidates = by_title.get(title_key(entry.title), [])
            if not candidates:
                loose = loose_title(entry.title)
                if loose:
                    loose_matches = by_loose_title.get(loose, [])
                    if len(loose_matches) == 1:
                        candidates = loose_matches
        if not candidates:
            unmatched.append({"artist": entry.artist, "title": entry.title})
            continue
        track = max(candidates, key=lambda c: played.get(c["id"], 0))
        resolved.append(
            {
                "id": track["id"],
                "title": track["title"],
                "artist": track["artist"],
                "plays": played.get(track["id"], 0),
            }
        )

    unique = {t["id"]: t for t in resolved}
    total = len(unique)
    heard = sum(1 for t in unique.values() if t["plays"] > 0)
    pct = round(100 * heard / total, 1) if total else 0
    shared_artists = sorted(
        {t["artist"] for t in unique.values() if t["plays"] > 0},
        key=lambda a: sum(t["plays"] for t in unique.values() if t["artist"] == a),
        reverse=True,
    )
    return {
        "kind": "playlist",
        "score": pct,
        "label": f"{heard} of {total} tracks heard",
        "matched": total,
        "heard": heard,
        "total": len(entries),
        "unmatched_count": len(unmatched),
        "unmatched": unmatched[:25],
        "unheard": [t for t in unique.values() if t["plays"] == 0][:25],
        "heard_tracks": sorted(unique.values(), key=lambda t: t["plays"], reverse=True)[:25],
        "shared_artists": shared_artists[:20],
        "range": range_key or "all",
        "explanation": "Share of recognizable tracks you have played.",
    }


_LB_PLAYLIST = re.compile(r"listenbrainz\.org/playlist/([0-9a-fA-F-]{36})")
_LB_USER = re.compile(r"listenbrainz\.org/user/([^/?#]+)")
_LASTFM_USER = re.compile(r"last\.fm/user/([^/?#]+)")
_SPOTIFY = re.compile(r"(open\.spotify\.com|spotify\.com)/(playlist|user)/([^/?#]+)")


def resolve_url(value: str) -> dict:
    value = (value or "").strip()
    if not value:
        raise CompareError("Paste a playlist or profile URL.")
    if not re.match(r"^https?://", value, re.I):
        raise CompareError("Links must start with http:// or https://")
    parsed = urllib.parse.urlparse(value)
    host = (parsed.hostname or "").lower()
    if host not in ("listenbrainz.org", "www.listenbrainz.org", "last.fm", "www.last.fm", "open.spotify.com", "spotify.com"):
        raise CompareError("Supported links: public ListenBrainz playlists and profiles, Last.fm profiles, and Spotify (track lists only).")
    if _SPOTIFY.search(value):
        raise CompareError(
            "Spotify restricts public playlist contents to the playlist owner. "
            "Export the playlist as CSV or paste an Artist – Track list instead."
        )
    if m := _LB_PLAYLIST.search(value):
        return {"kind": "playlist", "provider": "listenbrainz", "id": m.group(1)}
    if m := _LB_USER.search(value):
        return {"kind": "profile", "provider": "listenbrainz", "id": urllib.parse.unquote(m.group(1))}
    if m := _LASTFM_USER.search(value):
        return {"kind": "profile", "provider": "lastfm", "id": urllib.parse.unquote(m.group(1))}
    raise CompareError("That link doesn't contain a supported playlist or profile.")


def load_listenbrainz_playlist(playlist_id: str) -> list[Entry]:
    data = _fetch_json(f"https://api.listenbrainz.org/1/playlist/{playlist_id}")
    playlist = data.get("playlist", {})
    entries = []
    for track in playlist.get("track", []):
        title = track.get("title") or ""
        artist = track.get("creator") or ""
        if not artist and track.get("artist_identifiers"):
            artist = str(track["artist_identifiers"][0])
        if title:
            entries.append(Entry(artist, title))
    if not entries:
        raise CompareError("That ListenBrainz playlist has no readable tracks.")
    return _dedupe(entries)


def load_profile(provider: str, profile: str, cfg: Config) -> list[dict]:
    if provider == "listenbrainz":
        data = _fetch_json(
            f"https://api.listenbrainz.org/1/stats/user/{urllib.parse.quote(profile)}/artists"
            "?range=all_time&count=50&offset=0"
        )
        artists = data.get("payload", {}).get("artists", [])
        return [
            {"name": a.get("artist_name") or "", "plays": int(a.get("listen_count") or 0)}
            for a in artists
            if a.get("artist_name")
        ]
    if provider == "lastfm":
        key = cfg.compare.lastfm_api_key
        if not key:
            raise CompareError(
                "Last.fm profiles need a free API key. Add compare.lastfm_api_key to config.toml, "
                "or use a public ListenBrainz profile."
            )
        data = _fetch_json(
            "https://ws.audioscrobbler.com/2.0/?"
            + urllib.parse.urlencode(
                {
                    "method": "user.gettopartists",
                    "user": profile,
                    "api_key": key,
                    "format": "json",
                    "period": "overall",
                    "limit": 50,
                }
            )
        )
        rows = data.get("topartists", {}).get("artist", [])
        return [{"name": r.get("name", ""), "plays": int(r.get("playcount") or 0)} for r in rows if r.get("name")]
    raise CompareError("Unknown profile provider.")


def profile_match(
    cfg: Config, db: Database, provider: str, profile: str, *, range_key: str = "all", source: str = "all"
) -> dict:
    their_rows = load_profile(provider, profile, cfg)
    if not their_rows:
        raise CompareError("That profile has no public listening statistics yet.")
    dash = build_dashboard(cfg, db, range_key=range_key, source=source)
    my_rows = [{"name": a["name"], "plays": a["plays"]} for a in dash["top"]["artists"][:50]]
    their_rows = their_rows[:50]
    if not my_rows:
        raise CompareError("You have no plays in that period yet.")
    my_total = sum(r["plays"] for r in my_rows) or 1
    their_total = sum(r["plays"] for r in their_rows) or 1
    my_share = {artist_key(r["name"]): (r["name"], r["plays"] / my_total, r["plays"]) for r in my_rows}
    their_share = {artist_key(r["name"]): (r["name"], r["plays"] / their_total, r["plays"]) for r in their_rows}
    their_variants: dict[str, str] = {}
    for key, value in their_share.items():
        for variant in artist_variants(value[0]):
            their_variants.setdefault(variant, key)
    keys = set(my_share) | set(their_share)
    score = 0.0
    shared = []
    used: set[str] = set()
    for key in keys:
        mine = my_share.get(key)
        theirs = their_share.get(key)
        their_key = key
        if mine and not theirs:
            for variant in artist_variants(mine[0]):
                candidate = their_variants.get(variant)
                if candidate:
                    their_key = candidate
                    theirs = their_share[candidate]
                    break
        if not mine or not theirs or their_key in used:
            continue
        used.add(their_key)
        share = min(mine[1], theirs[1])
        score += share
        shared.append(
            {
                "name": theirs[0],
                "your_share": round(mine[1] * 100, 1),
                "their_share": round(theirs[1] * 100, 1),
                "you": mine[2],
                "them": theirs[2],
            }
        )
    shared.sort(key=lambda x: min(x["your_share"], x["their_share"]), reverse=True)
    return {
        "kind": "profile",
        "provider": provider,
        "profile": profile,
        "score": round(score * 100, 1),
        "label": f"{len(shared)} shared artists",
        "shared_artists": shared[:20],
        "overlap_count": len(shared),
        "my_top": my_rows[:10],
        "their_top": their_rows[:10],
        "range": range_key or "all",
        "explanation": "Overlap of artist shares (top 50 each).",
    }


def compare(cfg: Config, db: Database, payload: dict) -> dict:
    mode = (payload.get("mode") or "text").strip()
    range_key = payload.get("range") or "all"
    source = payload.get("source") or "all"
    if mode == "url":
        target = resolve_url(payload.get("value", ""))
        if target["kind"] == "playlist":
            if target["provider"] == "listenbrainz":
                entries = load_listenbrainz_playlist(target["id"])
                return {**match_playlist(cfg, db, entries, range_key=range_key, source=source), "provider": "listenbrainz"}
            raise CompareError("Unsupported playlist provider.")
        return {**profile_match(cfg, db, target["provider"], target["id"], range_key=range_key, source=source)}
    entries = parse_track_list(payload.get("value", ""))
    return match_playlist(cfg, db, entries, range_key=range_key, source=source)
