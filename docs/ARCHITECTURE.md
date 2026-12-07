# Architecture

MuseStat is four layers: capture, canonical history, analytics, and presentation.
Only capture is source-specific.

```text
source adapter → SourceTrack / SourcePlay → tracks + plays → analytics JSON → web app
                                                         ↘ static snapshot → GitHub Pages
```

## Runtime pieces

| Piece | Responsibility |
| --- | --- |
| `sources/adapters.py` | Convert one external system into tracks and dated plays |
| `sources/store.py` | Idempotent SQLite writes for tracks, source maps, plays |
| `sync.py` | Run each configured source, record success/failure, isolate failures |
| `identity.py` | Match the same recording across sources |
| `analytics.py` | Date ranges, rankings, heatmaps, streaks, Wrapped |
| `compare.py` | Playlist parsing and public profile overlap |
| `api.py` | Local JSON API + static frontend hosting |
| `publish.py` | Allowlisted static snapshot + Git handoff |
| `cli.py` | Setup, sync, serve, publish, backup, tasks |

## Data model

SQLite is the only store. The important tables:

- `tracks` — canonical recordings (`id`, title, artist, album, duration, MBID,
  normalized keys).
- `source_tracks` — each source's own track row and its mapping to a canonical
  track. A source can have its own title/artist spelling.
- `plays` — dated events. Unique on `(source, source_id, played_at, occurrence)`.
  `occurrence` preserves repeats that share one timestamp.
- `legacy_plays` — undated lifetime counts from sources that expose totals but
  not history. Only used in all-time rankings.
- `sync_runs` — per-source run status, message, and play count.
- `meta` — internal bookkeeping.

`source` is a configured source `id`, never a player name. Renaming a source or
changing its color does not rewrite history.

## Sync flow

1. Load `[[sources]]` from config (legacy `[musicbee]` / `[navidrome]` sections
   are converted on load).
2. For each source, create a `sync_runs` row.
3. The adapter returns `SourceTrack` records and dated plays.
4. `identity.resolve()` maps each source track to a canonical track.
5. Plays are inserted with an occurrence index. Re-running imports is safe.
6. The run is marked `ok` or `error`. One source failing does not stop others.

### Occurrence counting

Some systems (Navidrome, ListenBrainz, Last.fm) may return several listens of one
track with the same timestamp, especially after offline playback. MuseStat groups
them by `(source_id, played_at)` and adds only the missing occurrences. Replays
increase the occurrence count; duplicates do not.

### Earlier counts

MBXHub exposes a lifetime `playCount` and one `lastPlayed`. MuseStat records the
last play as a dated anchor and stores the remaining lifetime count as an
undated earlier count. Analytics keeps `recorded` and `earlier` totals separate
so the dashboard never invents dates.

## Identity matching

Order: manual override → MusicBrainz recording ID → artist + title with duration
within 8 seconds → loose title fallback. Duration is a guard against merging live
and studio versions. Matching is metadata-only; file paths are not used.

## Analytics payload

`build_dashboard()` returns source-agnostic JSON:

```json
{
  "meta": { "sources": [{"id": "phone", "label": "Phone", "color": "#2f5fd0"}] },
  "summary": {"plays": 100, "legacy": 0, "by_source": {"phone": 100}},
  "sources": [{"id": "phone", "label": "Phone", "color": "...", "plays": 100}],
  "series": {
    "daily": [{"date": "2026-12-07", "counts": {"phone": 4}, "total": 4}],
    "weekly": [],
    "monthly": []
  },
  "top": {
    "tracks": [{"title": "...", "plays": 4, "by_source": {"phone": 4}}]
  }
}
```

Range helpers are in `analytics.py`. Calendar buckets use the configured
timezone. Ambiguous timing stays in totals but is excluded from the hour grid.

## Frontend

The web app consumes source labels, colors, and stats from the API. There are no
player-specific branches. In local mode it fetches the FastAPI endpoints. In
static mode it reads `data/index.json` and per-range JSON; compare runs against
`data/compare.json`.

## Extension points

- **New source:** `SourceAdapter` + registry.
- **New metric:** add to `analytics.py`, then render it in a view.
- **New comparison provider:** add a loader in `compare.py`; compare results are
  provider-agnostic.
- **New publish target:** `publish.py` builds a directory first; the Git handoff
  can be replaced with any static host.

## Privacy boundary

Everything before `publish.py` stays local. The publish step builds a staging
directory, validates filenames and JSON keys, preserves `.git`, swaps files, and
then commits. The allowlist rejects databases, logs, configs, source maps,
private fields, and possible local paths.
