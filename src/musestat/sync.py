from __future__ import annotations

from datetime import datetime, timezone

from .config import Config, SourceSpec
from .db import Database
from .sources.adapters import build_adapter
from .sources.base import SyncResult
from .sources.store import finish_run, start_run


def sync_source(cfg: Config, db: Database, spec: SourceSpec) -> SyncResult:
    result = SyncResult(spec.id, True, started_at=datetime.now(timezone.utc))
    conn = db.connect()
    run_id = start_run(conn, spec.id)
    conn.commit()
    try:
        adapter = build_adapter(spec, cfg)
        adapter.sync(db, conn, result)
        result.finished_at = datetime.now(timezone.utc)
    except Exception as exc:  # noqa: BLE001 - a broken source must not stop the others
        result.ok = False
        result.message = f"{type(exc).__name__}: {exc}"
        result.finished_at = datetime.now(timezone.utc)
    with conn:
        finish_run(conn, run_id, result)
    return result


def sync_all(cfg: Config, db: Database, sources: str = "all") -> list[SyncResult]:
    specs = cfg.resolved_sources()
    if sources != "all":
        specs = [spec for spec in specs if spec.id == sources]
        if not specs:
            return [
                SyncResult(
                    sources,
                    False,
                    message=f"source '{sources}' is not configured",
                    finished_at=datetime.now(timezone.utc),
                )
            ]
    return [sync_source(cfg, db, spec) for spec in specs]


def _legacy_spec(cfg: Config, source_type: str) -> SourceSpec | None:
    return next((spec for spec in cfg.resolved_sources() if spec.type == source_type), None)


def sync_musicbee(cfg: Config, db: Database) -> SyncResult:
    """Compatibility wrapper for callers that target the MBXHub adapter."""
    spec = _legacy_spec(cfg, "mbxhub") or SourceSpec(
        id="musicbee",
        type="mbxhub",
        label="MusicBee",
        color="#131312",
        options={"base_url": cfg.musicbee.base_url, "recent_days": cfg.musicbee.recent_days},
    )
    return sync_source(cfg, db, spec)


def sync_navidrome(cfg: Config, db: Database) -> SyncResult:
    """Compatibility wrapper for callers that target the Navidrome DB adapter."""
    spec = _legacy_spec(cfg, "navidrome_db") or SourceSpec(
        id="navidrome",
        type="navidrome_db",
        label="Navidrome",
        color="#d4472b",
        options={"db_path": cfg.navidrome.db_path, "user": cfg.navidrome.user},
    )
    return sync_source(cfg, db, spec)
