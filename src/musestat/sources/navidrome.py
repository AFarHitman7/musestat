from __future__ import annotations

import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from urllib.parse import quote

from ..config import NavidromeConfig


class NavidromeError(RuntimeError):
    pass


class NavidromeSource:
    """Read-only access to Navidrome's local SQLite database."""

    def __init__(self, config: NavidromeConfig):
        self.config = config
        self.db_path = Path(config.db_path)
        if not self.db_path.is_file():
            raise NavidromeError(f"Navidrome database not found: {self.db_path}")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = self._open(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def _open(self, path: Path) -> sqlite3.Connection:
        uri = "file:" + quote(str(path).replace("\\", "/"), safe="/:") + "?mode=ro"
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only = ON")
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='scrobbles'"
            ).fetchone():
                conn.close()
                raise NavidromeError(
                    "Navidrome scrobble history is missing. Upgrade to 0.59 or newer and enable it."
                )
            conn.execute("SELECT 1 FROM scrobbles LIMIT 1").fetchone()
            return conn
        except NavidromeError:
            raise
        except sqlite3.Error:
            # A busy WAL writer can block a read-only attach. Work from a copy
            # in MuseStat's temp area, never inside the Navidrome data folder.
            import tempfile

            temp_dir = Path(tempfile.mkdtemp(prefix="musestat-nav-"))
            target = temp_dir / "navidrome.db"
            shutil.copy2(path, target)
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(path) + suffix)
                if sidecar.exists():
                    shutil.copy2(sidecar, Path(str(target) + suffix))
            conn = sqlite3.connect(target, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only = ON")
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='scrobbles'"
            ).fetchone():
                conn.close()
                raise NavidromeError(
                    "Navidrome scrobble history is missing. Upgrade to 0.59 or newer and enable it."
                )
            return conn

    def resolve_user(self) -> tuple[str, str]:
        with self.connect() as conn:
            if self.config.user:
                row = conn.execute(
                    "SELECT id,user_name FROM user WHERE user_name=? COLLATE NOCASE",
                    (self.config.user,),
                ).fetchone()
                if not row:
                    raise NavidromeError(f"Navidrome user not found: {self.config.user}")
                return row["id"], row["user_name"]
            row = conn.execute(
                """SELECT u.id,u.user_name,COUNT(s.rowid) AS n
                   FROM user u LEFT JOIN scrobbles s ON s.user_id=u.id
                   GROUP BY u.id ORDER BY n DESC LIMIT 1"""
            ).fetchone()
            if not row:
                raise NavidromeError("No Navidrome users found")
            return row["id"], row["user_name"]

    def tracks(self) -> list[dict]:
        user_id, _ = self.resolve_user()
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT DISTINCT m.*
                   FROM scrobbles s JOIN media_file m ON m.id=s.media_file_id
                   WHERE s.user_id=? ORDER BY m.title""",
                (user_id,),
            ).fetchall()
            return [self._track(row) for row in rows]

    def play_groups(self) -> list[tuple[str, int, int]]:
        """(media_file_id, submission_time, occurrences), deduplicated."""
        user_id, _ = self.resolve_user()
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT media_file_id, submission_time, COUNT(*) AS n
                   FROM scrobbles WHERE user_id=?
                   GROUP BY media_file_id, submission_time
                   ORDER BY submission_time""",
                (user_id,),
            ).fetchall()
            return [(r["media_file_id"], int(r["submission_time"]), int(r["n"])) for r in rows]

    def coverage(self) -> tuple[datetime | None, datetime | None]:
        user_id, _ = self.resolve_user()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT MIN(submission_time) AS a, MAX(submission_time) AS b FROM scrobbles WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if not row or not row["a"]:
                return None, None
            return (
                datetime.fromtimestamp(row["a"], timezone.utc),
                datetime.fromtimestamp(row["b"], timezone.utc),
            )

    def user_label(self) -> str:
        return self.resolve_user()[1]

    @staticmethod
    def _track(row: sqlite3.Row) -> dict:
        return {
            "source_id": row["id"],
            "title": row["title"] or "",
            "artist": row["artist"] or row["album_artist"] or "",
            "album": row["album"] or "",
            "album_artist": row["album_artist"] or "",
            "duration_s": round(float(row["duration"]), 2) if row["duration"] else None,
            "genre": row["genre"] or "",
            "mbid": row["mbz_recording_id"] or "",
            "path": row["path"] or "",
            "play_count": 0,
            "skip_count": None,
            "last_played": None,
            "raw": {},
        }
