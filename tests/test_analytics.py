from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from musestat.analytics import build_dashboard, build_wrapped, played_track_counts
from musestat.db import Database
from tests.conftest import insert_play, insert_track


def local_at(day, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=ZoneInfo("Asia/Kolkata"))


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_history(db: Database) -> None:
    tz = ZoneInfo("Asia/Kolkata")
    today = datetime.now(tz).date()
    with db.tx() as conn:
        insert_track(conn, "t1", "Goodbye Weekend", "Mac DeMarco", "Salad Days", "Indie Rock", 200)
        insert_track(conn, "t2", "The Moment", "Tame Impala", "Currents", "Psychedelic", 200)
        insert_track(conn, "t3", "Old Song", "Navidrome Only", "Past", "Jazz", 200)

        plays = [
            ("t1", today, 10, "navidrome", "exact"),
            ("t1", today, 11, "musicbee", "exact"),
            ("t2", today, 12, "navidrome", "ambiguous"),
            ("t1", today - timedelta(days=1), 10, "navidrome", "exact"),
            ("t1", today - timedelta(days=2), 10, "musicbee", "exact"),
            ("t2", today - timedelta(days=5), 10, "navidrome", "exact"),
            ("t1", today - timedelta(days=20), 10, "navidrome", "exact"),
            ("t3", today - timedelta(days=400), 10, "navidrome", "exact"),
        ]
        for index, (track, day, hour, source, confidence) in enumerate(plays):
            insert_play(
                conn,
                track,
                iso(local_at(day, hour)),
                source=source,
                confidence=confidence,
                occurrence=index,
            )
        conn.execute(
            """INSERT INTO legacy_plays(source,source_id,track_id,count,last_played,updated_at)
               VALUES('musicbee','legacy-t1','t1',5,?,?)""",
            (iso(local_at(today, 9)), iso(local_at(today, 9))),
        )


def test_range_counts_and_legacy_separation(cfg, db):
    seed_history(db)
    week = build_dashboard(cfg, db, range_key="7d")
    assert week["summary"]["plays"] == 6
    assert week["summary"]["legacy"] == 0
    assert week["summary"]["ambiguous_plays"] == 1
    assert week["summary"]["active_days"] == 4
    assert week["summary"]["longest_streak"] == 3
    assert week["summary"]["current_streak"] == 3
    assert week["summary"]["listening_seconds"] == 1200
    assert week["summary"]["busiest_day"]["plays"] == 3

    month = build_dashboard(cfg, db, range_key="30d")
    assert month["summary"]["plays"] == 7

    everything = build_dashboard(cfg, db, range_key="all")
    assert everything["summary"]["plays"] == 8
    assert everything["summary"]["legacy"] == 5
    assert everything["summary"]["total_including_legacy"] == 13
    top = everything["top"]["tracks"][0]
    assert top["id"] == "t1"
    assert top["plays"] == 5
    assert top["legacy"] == 5

    assert sum(sum(row) for row in week["heatmap"]["cells"]) == 5
    assert played_track_counts(cfg, db, "7d")["t1"] == 4


def test_source_filter_and_wrapped(cfg, db):
    seed_history(db)
    musicbee = build_dashboard(cfg, db, range_key="all", source="musicbee")
    assert musicbee["summary"]["plays"] == 2
    assert musicbee["summary"]["legacy"] == 5
    assert len(musicbee["sources"]) == 1
    assert musicbee["sources"][0]["id"] == "musicbee"

    year = build_wrapped(cfg, db, datetime.now(ZoneInfo("Asia/Kolkata")).year)
    assert year["summary"]["plays"] == 7
    assert year["summary"]["legacy"] == 0
    assert year["traits"]
    assert year["top"]["artists"]


def test_ambiguity_stays_out_of_hour_grid_but_counts(cfg, db):
    seed_history(db)
    week = build_dashboard(cfg, db, range_key="7d")
    total_cells = sum(sum(row) for row in week["heatmap"]["cells"])
    assert total_cells == week["summary"]["plays"] - week["summary"]["ambiguous_plays"]


def test_daylight_saving_safe_local_boundaries(cfg, db):
    cfg.timezone = "America/New_York"
    with db.tx() as conn:
        insert_track(conn, "t1", "Edge", "Artist")
        # 2026-03-08 is the US spring-forward day.
        insert_play(conn, "t1", "2026-03-08T06:30:00Z")
        insert_play(conn, "t1", "2026-03-09T12:00:00Z")
    dash = build_dashboard(cfg, db, range_key="custom", from_day="2026-03-08", to_day="2026-03-08")
    assert dash["summary"]["plays"] == 1
    assert dash["series"]["daily"][0]["date"] == "2026-03-08"
