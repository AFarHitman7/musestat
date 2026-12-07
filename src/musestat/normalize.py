from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta, timezone

_WS = re.compile(r"[^a-z0-9]+")
_EDITION = re.compile(
    r"\b(remaster(ed)?|deluxe|expanded|special edition|anniversary edition|mono|stereo|"
    r"single version|album version|radio edit|bonus track|explicit|clean)\b"
)
_LOOSE = re.compile(r"\b(19|20)\d{2}\b|\b(remaster(ed)?|deluxe|expanded|edition|mono|stereo|version|mix|bonus|explicit|clean)\b")


def text(value: str | None) -> str:
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii")
    return _WS.sub(" ", ascii_text.lower()).strip()


def artist_key(value: str | None) -> str:
    return text(value)


_SPLIT_ARTISTS = re.compile(r"\s*(?:;|,| feat\.?| featuring )\s*", re.I)


def artist_variants(value: str | None) -> set[str]:
    """The full credit plus its primary artists, for tag variants."""
    full = artist_key(value)
    variants = {full} if full else set()
    for part in _SPLIT_ARTISTS.split(value or ""):
        key = artist_key(part)
        if key:
            variants.add(key)
    return variants


def title_key(value: str | None) -> str:
    base = text(value)
    # "Song - Remastered 2011" and "Song" should resolve to the same recording
    # when durations agree; version markers are stripped here, then duration
    # guards against collapsing genuinely different versions.
    base = _EDITION.sub(" ", base)
    return _WS.sub(" ", base).strip()


def loose_title(value: str | None) -> str:
    """A matching fallback for tag variants like 'Song - 2008 Remastered'."""
    base = title_key(value)
    base = _LOOSE.sub(" ", base)
    return _WS.sub(" ", base).strip()


def clean_title(value: str | None) -> str:
    return (value or "").strip()


def display(value: str | None, fallback: str = "Unknown") -> str:
    value = (value or "").strip()
    return value or fallback


def parse_minute_local(value: str | None, tz_name: str) -> datetime | None:
    """Parse MBXHub's 'DD-MM-YYYY HH:MM' local timestamp."""
    if not value:
        return None
    try:
        from zoneinfo import ZoneInfo

        naive = datetime.strptime(value.strip(), "%d-%m-%Y %H:%M")
        return naive.replace(tzinfo=ZoneInfo(tz_name))
    except (ValueError, KeyError):
        return None


def local_day_key(dt_utc: datetime, tz_name: str) -> str:
    from zoneinfo import ZoneInfo

    return dt_utc.astimezone(ZoneInfo(tz_name)).strftime("%Y-%m-%d")


def local_parts(dt_utc: datetime, tz_name: str) -> tuple[str, int, int, int]:
    from zoneinfo import ZoneInfo

    local = dt_utc.astimezone(ZoneInfo(tz_name))
    return local.strftime("%Y-%m-%d"), local.year, local.weekday(), local.hour


def start_of_day_utc(day: str, tz_name: str) -> datetime:
    from zoneinfo import ZoneInfo

    local = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=ZoneInfo(tz_name))
    return local.astimezone(timezone.utc)


def add_days(day: str, days: int) -> str:
    return (datetime.strptime(day, "%Y-%m-%d") + timedelta(days=days)).strftime("%Y-%m-%d")
