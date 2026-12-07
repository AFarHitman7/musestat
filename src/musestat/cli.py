from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import __version__
from .analytics import build_dashboard, range_options
from .compare import CompareError, compare
from .config import Config, NavidromeConfig, load_config, save_config
from .db import Database
from .publish import publish
from .sources.adapters import build_adapter
from .sources.navidrome import NavidromeError, NavidromeSource
from .sync import sync_all

PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DETACHED = sys.stdout is None or sys.stderr is None

def _cfg(args: argparse.Namespace) -> Config:
    return load_config(Path(args.config) if getattr(args, "config", None) else None)


def _db(cfg: Config) -> Database:
    return Database(cfg.db_path)


def cmd_init(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    if cfg.config_path and not cfg.config_path.exists():
        save_config(cfg)
    db = _db(cfg)
    with db:
        pass
    nav_spec = next((spec for spec in cfg.resolved_sources() if spec.type == "navidrome_db"), None)
    if nav_spec and not nav_spec.options.get("user"):
        try:
            source = NavidromeSource(
                NavidromeConfig(
                    db_path=str(nav_spec.options.get("db_path", cfg.navidrome.db_path)),
                    user="",
                )
            )
            _, user = source.resolve_user()
            if cfg.sources:
                nav_spec.options["user"] = user
            else:
                cfg.navidrome.user = user
            save_config(cfg)
        except NavidromeError:
            pass
    print(f"MuseStat {__version__}")
    print(f"Data:    {cfg.data_dir}")
    print(f"Database:{cfg.db_path}")
    print(f"Config:  {cfg.config_path}")
    print(f"Web:     {cfg.web_dist}{'' if (cfg.web_dist / 'index.html').is_file() else ' (not built yet)'}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    ok = True
    print("MuseStat doctor")
    print(f"  version           {__version__}")
    print(f"  data directory    {cfg.data_dir}")
    print(f"  database          {cfg.db_path} {'ok' if cfg.db_path.exists() else 'missing (run init)'}")
    print(f"  timezone          {cfg.timezone}")

    for spec in cfg.resolved_sources():
        try:
            adapter = build_adapter(spec, cfg)
            info = adapter.doctor()
            detail = info.get("detail", "")
            print(f"  {spec.label:<18}{'ok' if info.get('ok') else 'error':5} {detail}")
            if not info.get("ok"):
                ok = False
        except Exception as exc:  # noqa: BLE001
            ok = False
            print(f"  {spec.label:<18}error {type(exc).__name__}: {exc}")

    if (cfg.web_dist / "index.html").is_file():
        print(f"  dashboard build   ok ({cfg.web_dist})")
    else:
        print(f"  dashboard build   missing (cd web && npm run build)")
    print(f"  publish directory {cfg.publish_dir}")
    print(f"  publish remote    {cfg.publish.remote or '(not configured)'}")
    print("  result            " + ("ok" if ok else "attention needed"))
    return 0 if ok else 1


def cmd_sync(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    db = _db(cfg)
    valid = {"all", *(spec.id for spec in cfg.resolved_sources())}
    if args.source not in valid:
        print(f"unknown source '{args.source}'. Configured: {', '.join(sorted(valid))}")
        return 1
    results = sync_all(cfg, db, args.source)
    if args.json:
        print(json.dumps([r.as_dict() for r in results], indent=2))
    else:
        for result in results:
            mark = "ok" if result.ok else "error"
            print(
                f"{result.source:10} {mark:5} plays +{result.plays_added:4} "
                f"tracks {result.tracks:4} legacy +{result.legacy_added:4}"
                + (f"  {result.message}" if result.message else "")
            )
    return 0 if all(r.ok for r in results) else 1


def cmd_status(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    db = _db(cfg)
    conn = db.connect()
    print(f"MuseStat {__version__}  {cfg.db_path}")
    for spec in cfg.resolved_sources():
        source = spec.id
        run = conn.execute(
            "SELECT * FROM sync_runs WHERE source=? ORDER BY id DESC LIMIT 1", (source,)
        ).fetchone()
        plays = conn.execute(
            "SELECT COUNT(*) AS n FROM plays WHERE source=?", (source,)
        ).fetchone()["n"]
        legacy = conn.execute(
            "SELECT COALESCE(SUM(count),0) AS n FROM legacy_plays WHERE source=?", (source,)
        ).fetchone()["n"]
        print(f"  {spec.label:18} plays {plays:5}  legacy {legacy:5}")
        if run:
            print(f"    last run   {run['finished_at']}  {run['status']}  +{run['plays_added']}")
            if run["message"]:
                print(f"    {run['message']}")
        else:
            print("    last run   never")
    ranges = ", ".join(r["key"] for r in range_options(cfg, db))
    print(f"  ranges      {ranges}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .api import create_app

    cfg = _cfg(args)
    db = _db(cfg)
    # pythonw.exe (used by the logon task) starts with sys.stdout/stderr set to
    # None. Uvicorn's logging needs writable streams, so give it a local log.
    if _DETACHED:
        log = (cfg.data_dir / "dashboard.log").open("a", buffering=1, encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = log
        if sys.stderr is None:
            sys.stderr = log
    host = args.host or cfg.server.host
    port = args.port or cfg.server.port
    print(f"MuseStat on http://{host}:{port}")
    uvicorn.run(create_app(cfg, db), host=host, port=port, log_level=args.log_level)
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    db = _db(cfg)
    result = publish(cfg, db, dry_run=args.dry_run, push=not args.no_push, init=args.init)
    print(json.dumps(result, indent=2))
    return 0


def cmd_daily(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    db = _db(cfg)
    results = sync_all(cfg, db, "all")
    failed = [r for r in results if not r.ok]
    for result in results:
        print(
            f"sync {result.source}: {'ok' if result.ok else 'error'} "
            f"+{result.plays_added} plays"
            + (f" ({result.message})" if result.message else "")
        )
    if failed and len(failed) == len(results) and not args.force:
        print("Publish skipped because both sources failed. Last good snapshot is untouched.")
        return 1
    if failed:
        print(
            "Publishing with a source warning: "
            + ", ".join(r.source for r in failed)
            + " did not sync. The last good data for that source is kept."
        )
    published = publish(cfg, db, push=not args.no_push, init=args.init)
    print(f"snapshot {published['generated_at']} -> {published['directory']}")
    print(published.get("git", {}).get("message", "built"))
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    if not cfg.db_path.exists():
        print("No database yet.")
        return 1
    backup_dir = cfg.data_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"musestat-{datetime.now():%Y%m%d-%H%M%S}.db"
    db = Database(cfg.db_path)
    with db:
        dest = __import__("sqlite3").connect(target)
        db.connect().backup(dest)
        dest.close()
    keep = args.keep
    files = sorted(backup_dir.glob("musestat-*.db"), reverse=True)
    for old in files[keep:]:
        old.unlink()
    print(f"backup {target} ({len(files[:keep])} kept)")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    db = _db(cfg)
    payload = {
        "mode": "url" if args.url else "text",
        "value": args.url or (Path(args.file).read_text(encoding="utf-8") if args.file else args.text or ""),
        "range": args.range,
        "source": args.source,
    }
    try:
        result = compare(cfg, db, payload)
    except CompareError as exc:
        print(f"compare error: {exc}")
        return 1
    print(json.dumps(result, indent=2))
    return 0


def cmd_install_task(args: argparse.Namespace) -> int:
    script = PROJECT_ROOT / "scripts" / "windows" / "install_tasks.ps1"
    if not script.is_file():
        print(f"missing script: {script}")
        return 1
    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-Python",
        sys.executable,
        "-Project",
        str(PROJECT_ROOT),
    ]
    return subprocess.run(cmd).returncode


def cmd_uninstall_task(args: argparse.Namespace) -> int:
    script = PROJECT_ROOT / "scripts" / "windows" / "uninstall_tasks.ps1"
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    ).returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="musestat", description="Local listening analytics")
    parser.add_argument("--config", help="path to config.toml")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create the database and config").set_defaults(func=cmd_init)
    sub.add_parser("doctor", help="check sources and build").set_defaults(func=cmd_doctor)

    sync = sub.add_parser("sync", help="import new plays")
    sync.add_argument("--source", default="all", help="all, or a configured source id")
    sync.add_argument("--json", action="store_true")
    sync.set_defaults(func=cmd_sync)

    sub.add_parser("status", help="show source coverage").set_defaults(func=cmd_status)

    serve = sub.add_parser("serve", help="run the private dashboard")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.add_argument("--log-level", default="warning")
    serve.set_defaults(func=cmd_serve)

    pub = sub.add_parser("publish", help="build and push the static snapshot")
    pub.add_argument("--dry-run", action="store_true")
    pub.add_argument("--no-push", action="store_true")
    pub.add_argument("--init", action="store_true", help="initialize the publish Git repository")
    pub.set_defaults(func=cmd_publish)

    daily = sub.add_parser("daily", help="sync all sources, then publish if healthy")
    daily.add_argument("--force", action="store_true")
    daily.add_argument("--no-push", action="store_true")
    daily.add_argument("--init", action="store_true")
    daily.set_defaults(func=cmd_daily)

    backup = sub.add_parser("backup", help="copy the local database")
    backup.add_argument("--keep", type=int, default=14)
    backup.set_defaults(func=cmd_backup)

    comp = sub.add_parser("compare", help="score a playlist or public profile")
    group = comp.add_mutually_exclusive_group(required=True)
    group.add_argument("--text", help="pasted Artist - Track list")
    group.add_argument("--file", help="playlist file")
    group.add_argument("--url", help="public ListenBrainz/Last.fm link")
    comp.add_argument("--range", default="all")
    comp.add_argument("--source", default="all")
    comp.set_defaults(func=cmd_compare)

    sub.add_parser("install-task", help="register Windows scheduled tasks").set_defaults(func=cmd_install_task)
    sub.add_parser("uninstall-task", help="remove Windows scheduled tasks").set_defaults(func=cmd_uninstall_task)
    return parser


def _attach_task_log() -> None:
    """Give detached (pythonw) runs a log instead of None streams."""
    if not _DETACHED:
        return
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MuseStat"
    try:
        base.mkdir(parents=True, exist_ok=True)
        log = (base / "task.log").open("a", buffering=1, encoding="utf-8")
    except OSError:
        log = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = log
    if sys.stderr is None:
        sys.stderr = log


def main(argv: list[str] | None = None) -> int:
    _attach_task_log()
    parser = build_parser()
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
