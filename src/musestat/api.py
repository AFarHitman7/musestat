from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .analytics import build_dashboard, build_wrapped, range_options
from .compare import CompareError, compare
from .config import Config
from .db import Database


def create_app(cfg: Config, db: Database) -> FastAPI:
    app = FastAPI(title="MuseStat", version=__version__, docs_url=None, redoc_url=None)

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__}

    @app.get("/api/meta")
    def meta() -> dict:
        conn = db.connect()
        years = sorted(
            {
                int(r["year"])
                for r in conn.execute("SELECT DISTINCT substr(played_at,1,4) AS year FROM plays")
                if str(r["year"]).isdigit()
            },
            reverse=True,
        )
        return {
            "version": __version__,
            "generated_at": conn.execute("SELECT datetime('now')").fetchone()[0],
            "timezone": cfg.timezone,
            "ranges": range_options(cfg, db),
            "years": years,
            "sources": [
                {"id": spec.id, "label": spec.label, "color": spec.color, "type": spec.type}
                for spec in cfg.resolved_sources()
            ],
            "compare": True,
            "static": False,
        }

    @app.get("/api/dashboard")
    def dashboard(
        range: str = "all",
        source: str = "all",
        from_day: str | None = None,
        to_day: str | None = None,
    ) -> dict:
        try:
            return build_dashboard(
                cfg, db, range_key=range, source=source, from_day=from_day, to_day=to_day
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/wrapped")
    def wrapped(year: int, source: str = "all") -> dict:
        try:
            return build_wrapped(cfg, db, year, source=source)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/compare")
    def compare_endpoint(payload: dict[str, Any]) -> dict:
        try:
            return compare(cfg, db, payload)
        except CompareError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"Comparison failed: {exc}") from exc

    @app.get("/api/status")
    def status() -> dict:
        conn = db.connect()
        sources = []
        for spec in cfg.resolved_sources():
            source = spec.id
            stats = conn.execute(
                """SELECT COUNT(*) AS plays, MIN(played_at) AS first, MAX(played_at) AS last
                   FROM plays WHERE source=?""",
                (source,),
            ).fetchone()
            tracks = conn.execute(
                "SELECT COUNT(*) AS n FROM source_tracks WHERE source=?", (source,)
            ).fetchone()["n"]
            legacy = conn.execute(
                "SELECT COALESCE(SUM(count),0) AS n FROM legacy_plays WHERE source=?", (source,)
            ).fetchone()["n"]
            run = conn.execute(
                "SELECT status,finished_at,message,plays_added FROM sync_runs WHERE source=? ORDER BY id DESC LIMIT 1",
                (source,),
            ).fetchone()
            sources.append(
                {
                    "id": source,
                    "label": spec.label,
                    "color": spec.color,
                    "type": spec.type,
                    "tracks": tracks,
                    "plays": int(stats["plays"] or 0),
                    "legacy": int(legacy or 0),
                    "first": stats["first"],
                    "last": stats["last"],
                    "last_sync": run["finished_at"] if run else None,
                    "status": run["status"] if run else "never",
                    "message": run["message"] if run else "",
                }
            )
        return {
            "version": __version__,
            "timezone": cfg.timezone,
            "database": str(db.path),
            "sources": sources,
            "publish": {
                "directory": str(cfg.publish_dir),
                "remote": cfg.publish.remote,
                "branch": cfg.publish.branch,
            },
            "web": {"built": (cfg.web_dist / "index.html").is_file(), "dist": str(cfg.web_dist)},
        }

    dist = cfg.web_dist
    if (dist / "index.html").is_file():
        assets = dist / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")
        for entry in dist.iterdir():
            if entry.is_file() and entry.name != "index.html":
                app.add_api_route(
                    f"/{entry.name}",
                    _file_route(entry),
                    methods=["GET"],
                    include_in_schema=False,
                )

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str) -> FileResponse:
            return FileResponse(dist / "index.html")

    return app


def _file_route(path: Path):
    def route() -> FileResponse:
        if not path.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(path)

    return route
