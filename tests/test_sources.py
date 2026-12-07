from pathlib import Path

from musestat.analytics import build_dashboard
from musestat.config import Config, SourceSpec, load_config, save_config
from musestat.db import Database
from musestat.sync import sync_all
from tests.conftest import insert_play, insert_track


def test_sources_array_round_trips(tmp_path: Path):
    path = tmp_path / "config.toml"
    path.write_text(
        """
[general]
timezone = "UTC"

[[sources]]
id = "archive"
type = "csv"
label = "Archive export"
color = "#207a61"
options = { path = "C:/music/history.csv" }
""",
        encoding="utf-8",
    )
    cfg = load_config(path)
    sources = cfg.resolved_sources()
    assert [source.id for source in sources] == ["archive"]
    assert sources[0].type == "csv"
    assert sources[0].color == "#207a61"
    assert sources[0].options["path"] == "C:/music/history.csv"

    save_config(cfg, path)
    reloaded = load_config(path)
    assert reloaded.resolved_sources()[0].id == "archive"
    assert reloaded.resolved_sources()[0].options["path"] == "C:/music/history.csv"


def test_csv_adapter_imports_from_any_export(tmp_path: Path):
    csv_path = tmp_path / "history.csv"
    csv_path.write_text(
        "played_at,title,artist,album,duration_s\n"
        "2026-11-01T10:00:00+00:00,Goodbye Weekend,Mac DeMarco,Salad Days,195\n"
        "2026-11-01T10:00:00+00:00,Goodbye Weekend,Mac DeMarco,Salad Days,195\n"
        "2026-11-02T10:00:00+00:00,The Moment,Tame Impala,Currents,241\n",
        encoding="utf-8",
    )
    cfg = Config(
        data_dir=tmp_path,
        db_path=tmp_path / "musestat.db",
        timezone="UTC",
        sources=[
            SourceSpec(
                id="archive",
                type="csv",
                label="Archive",
                color="#207a61",
                options={"path": str(csv_path)},
            )
        ],
    )
    db = Database(cfg.db_path)
    first = sync_all(cfg, db, "archive")[0]
    assert first.ok
    assert first.plays_added == 3
    assert first.tracks == 2
    second = sync_all(cfg, db, "archive")[0]
    assert second.plays_added == 0
    conn = db.connect()
    assert conn.execute("select count(*) from plays where source='archive'").fetchone()[0] == 3
    assert conn.execute("select count(*) from source_tracks where source='archive'").fetchone()[0] == 2


def test_three_sources_are_counted_generically(cfg, db):
    cfg.sources = [
        SourceSpec(id="local", type="csv", label="Laptop", color="#131312"),
        SourceSpec(id="phone", type="csv", label="Phone", color="#d4472b"),
        SourceSpec(id="archive", type="csv", label="Archive", color="#2f5fd0"),
    ]
    with db.tx() as conn:
        insert_track(conn, "t1", "One", "Artist")
        insert_play(conn, "t1", "2026-11-01T10:00:00Z", source="local", source_id="t1")
        insert_play(conn, "t1", "2026-11-01T11:00:00Z", source="phone", source_id="t1", occurrence=1)
        insert_play(conn, "t1", "2026-11-01T12:00:00Z", source="archive", source_id="t1", occurrence=2)
    dash = build_dashboard(cfg, db, range_key="all")
    assert dash["summary"]["plays"] == 3
    assert dash["summary"]["by_source"] == {"local": 1, "phone": 1, "archive": 1}
    assert {source["id"] for source in dash["sources"]} == {"local", "phone", "archive"}
    assert dash["series"]["weekly"][-1]["counts"]["phone"] >= 1
    track = dash["top"]["tracks"][0]
    assert track["by_source"]["local"] == 1
    assert track["by_source"]["phone"] == 1
    assert track["by_source"]["archive"] == 1


def test_unknown_source_returns_an_error(cfg, db):
    result = sync_all(cfg, db, "does-not-exist")[0]
    assert not result.ok
    assert "not configured" in result.message
