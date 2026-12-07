import subprocess
from pathlib import Path

import pytest

from musestat.publish import build_snapshot, publish_git, validate_snapshot
from tests.conftest import insert_play, insert_track


def seed(db):
    with db.tx() as conn:
        insert_track(conn, "t1", "Goodbye Weekend", "Mac DeMarco", "Salad Days", "Indie Rock")
        insert_play(conn, "t1", "2026-10-01T10:00:00Z")


def test_validate_snapshot_rejects_private_artifacts(tmp_path: Path):
    root = tmp_path / "site"
    (root / "data").mkdir(parents=True)
    (root / "index.html").write_text("<html></html>", encoding="utf-8")
    (root / "data" / "good.json").write_text('{"plays": 4}', encoding="utf-8")
    (root / "data" / "bad.json").write_text('{"path": "C:\\\\Users\\\\listener\\\\music"}', encoding="utf-8")
    (root / "library.db").write_text("nope", encoding="utf-8")
    problems = validate_snapshot(root)
    assert any("forbidden file" in p for p in problems)
    assert any("forbidden field" in p for p in problems)


def test_build_snapshot_writes_static_marker(cfg, db, tmp_path, monkeypatch):
    seed(db)
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html><head></head><body><div id='app'></div></body></html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('x')", encoding="utf-8")
    import musestat.publish as publish_module

    monkeypatch.setattr(publish_module, "ensure_web_build", lambda config: dist)
    cfg.publish.directory = str(tmp_path / "site")
    result = build_snapshot(cfg, db)
    site = tmp_path / "site"
    assert (site / "data" / "dashboard-all.json").is_file()
    assert (site / "data" / "wrapped-2026.json").is_file()
    assert (site / "data" / "compare.json").is_file()
    html = (site / "index.html").read_text(encoding="utf-8")
    assert "__MUSESTAT_STATIC__" in html
    assert result["files"] > 1
    assert validate_snapshot(site) == []


def test_publish_git_pushes_to_a_bare_remote(cfg, tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<html>one</html>", encoding="utf-8")
    cfg.publish.directory = str(site)
    cfg.publish.remote = str(remote)
    cfg.publish.branch = "main"

    first = publish_git(cfg, site, init=True, push=True)
    assert first["committed"] and first["pushed"]
    head = subprocess.run(
        ["git", "--git-dir", str(remote), "rev-parse", "main"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert len(head) == 40

    (site / "index.html").write_text("<html>two</html>", encoding="utf-8")
    second = publish_git(cfg, site, push=True)
    assert second["committed"] and second["pushed"]

    (site / "index.html").write_text("<html>two</html>", encoding="utf-8")
    third = publish_git(cfg, site, push=True)
    assert not third["committed"]


def test_publish_git_without_remote_commits_locally(cfg, tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<html>local</html>", encoding="utf-8")
    cfg.publish.directory = str(site)
    cfg.publish.remote = ""
    result = publish_git(cfg, site, init=True, push=True)
    assert result["committed"]
    assert not result["pushed"]
    assert "committed locally" in result["message"].lower()
