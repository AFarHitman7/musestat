import pytest

from musestat.compare import (
    CompareError,
    Entry,
    load_profile,
    match_playlist,
    parse_track_list,
    profile_match,
    resolve_url,
)
from tests.conftest import insert_play, insert_track


def seed(db):
    with db.tx() as conn:
        insert_track(conn, "t1", "Goodbye Weekend", "Mac DeMarco", "Salad Days", "Indie Rock")
        insert_track(conn, "t2", "Fly Me to the Moon - 2008 Remastered", "Frank Sinatra; Count Basie", "Nothing But The Best", "Jazz")
        insert_track(conn, "t3", "The Moment", "Tame Impala", "Currents", "Psychedelic")
        insert_track(conn, "t4", "Unplayed Track", "Tame Impala", "Currents", "Psychedelic")
        insert_play(conn, "t1", "2026-10-01T10:00:00Z", occurrence=0)
        insert_play(conn, "t1", "2026-10-02T10:00:00Z", occurrence=1)
        insert_play(conn, "t2", "2026-10-03T10:00:00Z", occurrence=2)
        insert_play(conn, "t3", "2026-10-04T10:00:00Z", occurrence=3)


def test_parse_text_and_csv():
    entries = parse_track_list("Mac DeMarco - Goodbye Weekend\n\nTame Impala – The Moment\n# comment\nStandalone Title")
    assert entries[0] == Entry("Mac DeMarco", "Goodbye Weekend")
    assert entries[1] == Entry("Tame Impala", "The Moment")
    assert entries[2] == Entry("", "Standalone Title")

    csv_text = "Artist,Title\nMac DeMarco,Goodbye Weekend\nTame Impala,The Moment\n"
    assert len(parse_track_list(csv_text)) == 2
    assert parse_track_list(csv_text)[0].artist == "Mac DeMarco"


def test_duplicate_entries_are_distinct_tracks():
    entries = parse_track_list("A - Song\nA - Song\nB - Song")
    assert len(entries) == 2


def test_playlist_match_handles_artist_variants_and_unmatched(cfg, db):
    seed(db)
    entries = [
        Entry("Mac DeMarco", "Goodbye Weekend"),
        Entry("Frank Sinatra", "Fly Me to the Moon"),
        Entry("Nobody At All", "Unfindable Song"),
    ]
    result = match_playlist(cfg, db, entries, range_key="all")
    assert result["matched"] == 2
    assert result["heard"] == 2
    assert result["score"] == 100.0
    assert result["unmatched_count"] == 1
    assert result["heard_tracks"][0]["artist"] == "Mac DeMarco"


def test_playlist_score_uses_distinct_tracks_and_selected_range(cfg, db):
    seed(db)
    entries = [
        Entry("Mac DeMarco", "Goodbye Weekend"),
        Entry("Frank Sinatra", "Fly Me to the Moon"),
        Entry("Tame Impala", "The Moment"),
    ]
    result = match_playlist(cfg, db, entries, range_key="all")
    assert result["matched"] == 3
    assert result["heard"] == 3
    assert result["score"] == 100.0

    entries.append(Entry("Tame Impala", "Unplayed Track"))
    result = match_playlist(cfg, db, entries, range_key="all")
    assert result["matched"] == 4
    assert result["heard"] == 3
    assert round(result["score"], 1) == 75.0


def test_resolve_supported_and_unsupported_urls():
    assert resolve_url("https://listenbrainz.org/playlist/12345678-1234-1234-1234-1234567890ab")["kind"] == "playlist"
    assert resolve_url("https://listenbrainz.org/user/rob/") == {
        "kind": "profile",
        "provider": "listenbrainz",
        "id": "rob",
    }
    assert resolve_url("https://www.last.fm/user/rj") == {
        "kind": "profile",
        "provider": "lastfm",
        "id": "rj",
    }
    with pytest.raises(CompareError, match="Spotify"):
        resolve_url("https://open.spotify.com/playlist/abc")
    with pytest.raises(CompareError, match="Supported links"):
        resolve_url("https://example.com/user/rob")


def test_profile_match_identical_top_lists_score_100(cfg, db, monkeypatch):
    seed(db)
    their = [
        {"name": "Mac DeMarco", "plays": 2},
        {"name": "Frank Sinatra", "plays": 1},
        {"name": "Tame Impala", "plays": 1},
    ]
    import musestat.compare as compare_module

    monkeypatch.setattr(compare_module, "load_profile", lambda provider, profile, config: their)
    result = profile_match(cfg, db, "listenbrainz", "someone", range_key="all")
    # The user's top artists are the same three artists; shares are normalized
    # within the top 50, so identical lists cap at 100.
    assert result["score"] == 100.0
    assert result["overlap_count"] == 3


def test_profile_match_disjoint_is_zero(cfg, db, monkeypatch):
    seed(db)
    their = [{"name": "Unknown One", "plays": 100}, {"name": "Unknown Two", "plays": 50}]
    import musestat.compare as compare_module

    monkeypatch.setattr(compare_module, "load_profile", lambda provider, profile, config: their)
    result = profile_match(cfg, db, "listenbrainz", "someone", range_key="all")
    assert result["score"] == 0
    assert result["overlap_count"] == 0


def test_lastfm_without_key_is_explained(cfg):
    with pytest.raises(CompareError, match="free API key"):
        load_profile("lastfm", "rj", cfg)
