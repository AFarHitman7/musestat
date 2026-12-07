from datetime import datetime
from zoneinfo import ZoneInfo

from musestat.normalize import (
    artist_key,
    artist_variants,
    local_day_key,
    local_parts,
    loose_title,
    parse_minute_local,
    title_key,
)


def test_title_key_strips_editions_and_punctuation():
    assert title_key("Fly Me To The Moon - 2008 Remastered") == "fly me to the moon 2008"
    assert title_key("You’re here that’s the thing") == "youre here thats the thing"
    assert title_key("AC/DC") == "ac dc"


def test_loose_title_removes_years_only_with_edition_context():
    assert loose_title("Fly Me To The Moon - 2008 Remastered") == "fly me to the moon"
    assert loose_title("1985") == ""


def test_artist_variants_split_credits_but_keep_full_credit():
    variants = artist_variants("Frank Sinatra; Count Basie")
    assert "frank sinatra count basie" in variants
    assert "frank sinatra" in variants
    assert "count basie" in variants
    assert artist_key("Frank Sinatra") in artist_variants("Frank Sinatra, Count Basie")


def test_musicbee_minute_is_local_time():
    parsed = parse_minute_local("26-11-2026 20:24", "Asia/Kolkata")
    assert parsed is not None
    assert parsed.utcoffset().total_seconds() == 19800
    assert parsed.hour == 20


def test_local_day_boundaries_follow_timezone():
    dt = datetime(2026, 12, 4, 18, 30, tzinfo=ZoneInfo("UTC"))
    assert local_day_key(dt, "Asia/Kolkata") == "2026-12-05"
    day, year, weekday, hour = local_parts(dt, "Asia/Kolkata")
    assert day == "2026-12-05"
    assert year == 2026
    assert hour == 0
