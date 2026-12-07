from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .analytics import build_dashboard, build_wrapped, range_options
from .config import Config
from .db import Database

FORBIDDEN_SUFFIXES = {
    ".db",
    ".sqlite",
    ".sqlite3",
    ".log",
    ".toml",
    ".env",
    ".py",
    ".pyc",
    ".map",
    ".bak",
}
FORBIDDEN_KEYS = {
    "db_path",
    "base_url",
    "user_name",
    "account",
    "token",
    "api_key",
    "password",
    "source_id",
    "path",
    "raw",
}
PATH_VALUE = re.compile(r"(?i)([a-z]:\\|/users/|/home/|\\\\[a-z0-9])")


def ensure_web_build(cfg: Config) -> Path:
    dist = cfg.web_dist
    if (dist / "index.html").is_file():
        return dist
    web = dist.parent
    if not (web / "package.json").is_file():
        raise RuntimeError(f"Web app not found at {web}")
    if not (web / "node_modules").is_dir():
        raise RuntimeError("Web dependencies are missing. Run `npm install` in web/ first.")
    subprocess.run(["npm", "run", "build"], cwd=web, check=True, shell=(__import__("os").name == "nt"))
    if not (dist / "index.html").is_file():
        raise RuntimeError("The web build did not produce index.html")
    return dist


def _json_dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _public_payload(payload: dict, recent_limit: int, recent_days: int = 30) -> dict:
    payload = json.loads(json.dumps(payload))
    for source in payload.get("sources", []):
        source.pop("message", None)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(0, recent_days))).strftime(
        "%Y-%m-%dT%H:%M"
    )
    recent = [row for row in payload.get("recent", []) if row.get("at", "") >= cutoff]
    payload["recent"] = recent[: max(0, recent_limit)]
    return payload


def build_compare_index(db: Database) -> dict:
    """A compact all-time index so the public page can compare playlists
    without exposing the database or calling the laptop."""
    conn = db.connect()
    rows = conn.execute(
        """SELECT t.title,t.artist,t.album,
                  (SELECT COUNT(*) FROM plays p WHERE p.track_id=t.id) AS plays,
                  (SELECT COALESCE(SUM(l.count),0) FROM legacy_plays l WHERE l.track_id=t.id) AS legacy
           FROM tracks t
           ORDER BY plays DESC, legacy DESC, t.artist, t.title"""
    ).fetchall()
    tracks = [
        [r["title"], r["artist"], r["album"] or "", int(r["plays"]), int(r["legacy"])]
        for r in rows
    ]
    artists: dict[str, int] = {}
    for _, artist, _, plays, legacy in tracks:
        artists[artist] = artists.get(artist, 0) + plays + legacy
    artist_rows = [
        [name, plays, 0] for name, plays in sorted(artists.items(), key=lambda item: item[1], reverse=True)[:200]
    ]
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tracks": tracks,
        "artists": artist_rows,
    }


def build_snapshot(cfg: Config, db: Database, out_dir: Path | None = None) -> dict:
    out_dir = Path(out_dir or cfg.publish_dir)
    dist = ensure_web_build(cfg)
    staging = out_dir.with_name(out_dir.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    shutil.copytree(dist, staging, dirs_exist_ok=True)
    index_file = staging / "index.html"
    if index_file.is_file():
        html = index_file.read_text(encoding="utf-8")
        marker = "<script>window.__MUSESTAT_STATIC__=true;</script>"
        if marker not in html:
            html = html.replace("</head>", f"{marker}</head>")
            index_file.write_text(html, encoding="utf-8")
    (staging / ".nojekyll").write_text("", encoding="utf-8")

    options = range_options(cfg, db)
    conn = db.connect()
    years = sorted(
        {
            int(r["year"])
            for r in conn.execute(
                "SELECT DISTINCT substr(played_at,1,4) AS year FROM plays"
            )
            if str(r["year"]).isdigit()
        },
        reverse=True,
    )
    today = datetime.now(timezone.utc).date()
    if today.year not in years:
        years.insert(0, today.year)

    index = {
        "version": 1,
        "static": True,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "timezone": cfg.timezone,
        "ranges": options,
        "years": years,
        "sources": [
            {"id": spec.id, "label": spec.label, "color": spec.color, "type": spec.type}
            for spec in cfg.resolved_sources()
        ],
        "recent_limit": cfg.publish.include_recent_plays,
    }
    _json_dump(staging / "data" / "index.json", index)
    _json_dump(staging / "data" / "compare.json", build_compare_index(db))

    for option in options:
        key = option["key"]
        payload = build_dashboard(cfg, db, range_key=key, source="all", public=True)
        payload = _public_payload(
            payload,
            cfg.publish.include_recent_plays,
            cfg.publish.include_recent_days,
        )
        filename = "dashboard-" + key.replace(":", "-") + ".json"
        _json_dump(staging / "data" / filename, payload)

    for year in years:
        wrapped = build_wrapped(cfg, db, year, source="all", public=True)
        wrapped.pop("heatmap", None)
        _json_dump(staging / "data" / f"wrapped-{year}.json", wrapped)

    _json_dump(
        staging / "data" / "meta.json",
        {
            "generated_at": index["generated_at"],
            "timezone": cfg.timezone,
            "coverage": build_dashboard(cfg, db, range_key="all")["meta"]["coverage"],
        },
    )
    (staging / ".musestat-publish").write_text("MuseStat static snapshot\n", encoding="utf-8")
    problems = validate_snapshot(staging)
    if problems:
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError("Snapshot validation failed: " + "; ".join(problems[:8]))

    if out_dir.exists():
        existing = [p for p in out_dir.iterdir() if p.name != ".git"]
        if existing and not (out_dir / ".musestat-publish").exists() and not (out_dir / ".git").exists():
            shutil.rmtree(staging, ignore_errors=True)
            raise RuntimeError(
                f"Refusing to replace {out_dir}: it is not an empty or MuseStat publish directory."
            )
        for child in out_dir.iterdir():
            if child.name == ".git":
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    else:
        out_dir.mkdir(parents=True)
    for child in staging.iterdir():
        shutil.move(str(child), out_dir / child.name)
    shutil.rmtree(staging, ignore_errors=True)
    return {
        "directory": str(out_dir),
        "generated_at": index["generated_at"],
        "ranges": [o["key"] for o in options],
        "years": years,
        "files": _file_count(out_dir),
    }


def _file_count(path: Path) -> int:
    return sum(1 for p in path.rglob("*") if p.is_file() and ".git" not in p.parts)


def validate_snapshot(root: Path) -> list[str]:
    problems: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if rel.parts and rel.parts[0] == ".git":
            continue
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            problems.append(f"forbidden file: {rel}")
        if path.suffix.lower() == ".json":
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                problems.append(f"invalid JSON: {rel} ({exc})")
                continue
            for key, value in _walk(data):
                if key.lower() in FORBIDDEN_KEYS:
                    problems.append(f"forbidden field '{key}' in {rel}")
                if isinstance(value, str) and PATH_VALUE.search(value) and key.lower() not in ("title", "artist", "album"):
                    problems.append(f"possible local path in '{key}' ({rel})")
    return sorted(set(problems))


def _walk(value: Any, key: str = "") -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    if isinstance(value, dict):
        for k, v in value.items():
            out.extend(_walk(v, k))
    elif isinstance(value, list):
        for item in value:
            out.extend(_walk(item, key))
    else:
        out.append((key, value))
    return out


def _git(args: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=check
    )


def publish_git(cfg: Config, out_dir: Path, *, push: bool = True, init: bool = False) -> dict:
    out_dir = Path(out_dir)
    result = {"directory": str(out_dir), "committed": False, "pushed": False, "message": ""}
    if out_dir.resolve() == Path.cwd().resolve():
        raise RuntimeError("Refusing to publish into the source repository.")
    git_dir = out_dir / ".git"
    if not git_dir.exists():
        if not init:
            result["message"] = "Snapshot built. Add a Git repository or run with --init to start one."
            return result
        _git(["init", "-b", cfg.publish.branch], out_dir)
        _git(["config", "user.name", "MuseStat"], out_dir)
        _git(["config", "user.email", "musestat@localhost"], out_dir)
    if cfg.publish.remote:
        remotes = _git(["remote"], out_dir)
        if "origin" not in remotes.stdout.split():
            _git(["remote", "add", "origin", cfg.publish.remote], out_dir)
        else:
            _git(["remote", "set-url", "origin", cfg.publish.remote], out_dir)
    _git(["add", "-A"], out_dir)
    status = _git(["status", "--porcelain"], out_dir)
    if status.stdout.strip():
        _git(["commit", "-m", f"MuseStat snapshot {date.today().isoformat()}"], out_dir)
        result["committed"] = True
    else:
        result["message"] = "Snapshot unchanged."
    if push and cfg.publish.remote:
        _git(["push", "-u", "origin", cfg.publish.branch], out_dir)
        result["pushed"] = True
        result["message"] = "Snapshot pushed."
    elif push:
        result["message"] = "Snapshot committed locally. Set publish.remote to push it."
    return result


def publish(cfg: Config, db: Database, *, dry_run: bool = False, push: bool = True, init: bool = False) -> dict:
    built = build_snapshot(cfg, db)
    if dry_run:
        return {**built, "dry_run": True}
    git = publish_git(cfg, cfg.publish_dir, push=push, init=init)
    return {**built, "git": git}
