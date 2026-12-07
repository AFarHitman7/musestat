# Sources

MuseStat is source-agnostic. MusicBee + Navidrome is the reference setup, not a
requirement. The dashboard, identity matching, analytics, Wrapped, compare tools,
and publishing work with any number of sources.

## The model

```
source adapter → SourceTrack / SourcePlay → canonical track → analytics → dashboard
```

Each source has:

- `id` — a stable key stored with every play (`musicbee`, `phone`, `archive`, …)
- `type` — an adapter from the registry
- `label` — visible name
- `color` — one color used in charts and legends
- `options` — adapter-specific settings

The database stores source IDs, not player names. Source colors and labels are
configuration, not code.

## Adapters shipped today

| Type | Reads | Good for |
| --- | --- | --- |
| `mbxhub` | MusicBee's MBXHub REST API | Windows MusicBee, with live library and lifetime counts |
| `navidrome_db` | Navidrome's local SQLite scrobble history | Navidrome 0.59+, local server |
| `listenbrainz` | ListenBrainz listens API | Any player/phone that scrobbles to ListenBrainz |
| `lastfm` | Last.fm `user.getRecentTracks` | Any player/phone that scrobbles to Last.fm |
| `csv` | A CSV export | Any other system, one-off migrations |

The first two adapters are specific integrations. The last three are generic
ingress points: if a player can scrobble to ListenBrainz/Last.fm, or export CSV,
it can feed MuseStat.

## Pick one source per device

Do **not** connect the same device through two sources. For example, if MusicBee
scrobbles to ListenBrainz and you also connect MBXHub, the same listen is counted
twice. Use:

- local MusicBee → `mbxhub`
- phone via Navidrome → `navidrome_db` (or ListenBrainz if the phone scrobbles there)
- another desktop player → ListenBrainz, Last.fm, or CSV
- old data → CSV import

## Config examples

### MusicBee + Navidrome

```toml
[[sources]]
id = "musicbee"
type = "mbxhub"
label = "MusicBee"
color = "#131312"
[sources.options]
base_url = "http://127.0.0.1:8080"
recent_days = 365

[[sources]]
id = "navidrome"
type = "navidrome_db"
label = "Navidrome"
color = "#d4472b"
[sources.options]
db_path = "C:/path/to/navidrome.db"
user = "your-user"
```

### Phone through ListenBrainz

```toml
[[sources]]
id = "listenbrainz"
type = "listenbrainz"
label = "Phone"
color = "#2f5fd0"
[sources.options]
user = "your-listenbrainz-user"
token = ""               # optional, for private history
max_pages = 10           # 100 listens per page
```

### A desktop player through Last.fm

```toml
[[sources]]
id = "lastfm"
type = "lastfm"
label = "Desktop"
color = "#207a61"
[sources.options]
user = "your-lastfm-user"
api_key = "your-lastfm-api-key"
pages = 10
```

### Any CSV export

Required columns: `played_at`, `title`, `artist`.
Optional: `album`, `album_artist`, `duration_s`, `genre`, `mbid`, `source_id`.

```toml
[[sources]]
id = "archive"
type = "csv"
label = "Archive"
color = "#6f4bb5"
[sources.options]
path = "C:/Users/you/history.csv"
delimiter = ","
encoding = "utf-8-sig"
```

`played_at` accepts ISO-8601 (with or without an offset) or Unix seconds.
Without an offset, MuseStat interprets it in the configured timezone. Repeating
the import is safe: plays are grouped by track and timestamp, and occurrence
counts prevent duplicates.

## Adding an adapter

1. Create a class in `src/musestat/sources/adapters.py` extending
   `SourceAdapter`.
2. Set `type`; implement `doctor()` and
   `sync(self, db, conn, result)`.
3. Use `store.ensure_source_track(...)` for metadata and
   `store.add_group(...)` or `store.add_plays(...)` for events.
4. Register the class in `ADAPTERS`.
5. Register it with `register_adapter(MyAdapter)` if it lives in another package.
6. Document its options in this file and add a fixture test.

The adapter owns capture only. It must not touch analytics or the frontend. The
core handles identity, duplicates, ranges, rankings, and publishing.

## What is strict and what is general

**General:** the ledger schema, source registry, identity matching, analytics,
year recap, compare tools, API, and static publishing. They do not know about
MusicBee or Navidrome.

**Strict:** capture. There is no universal local-player history API. A player
usually offers one of:

- a local REST/plugin API (MusicBee/MBXHub)
- a server database you can read (Navidrome)
- outgoing scrobbles (ListenBrainz/Last.fm)
- a file export (CSV)

MuseStat covers those four routes. A new player needs an adapter only if it has
none of them.

**Not included:** a universal Windows SMTC recorder. That would only observe
now-playing sessions, not a complete history, and is a separate background
service. Use scrobbling or an export for a player without an API.

## Recent limits

- ListenBrainz public history is paginated; `max_pages` caps the initial import.
  Use the account export + CSV for a full archive.
- Last.fm recent tracks are paginated; `pages` caps the import.
- Navidrome DB history only starts at 0.59 and only records submitted scrobbles.
- MusicBee lifetime counts can be imported, but only the last-played timestamp is
  recoverable; the rest becomes an undated "earlier" count.
