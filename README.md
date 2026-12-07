# MuseStat

Local-first listening analytics for the music sources you already use.

MuseStat combines multiple listening histories into one SQLite ledger, serves a
single-page dashboard, builds a yearly recap, scores playlist/profile overlap,
and publishes a static snapshot on your own schedule. The analytics run on your
machine; you choose what gets published.

- **Source-agnostic.** Add MusicBee, Navidrome, ListenBrainz, Last.fm, CSV, or
  your own adapter.
- **Local ledger.** SQLite, no hosted account, no required cloud service.
- **One dashboard.** Overview, Explore, Wrapped, Compare, and Status.
- **Static publishing.** Optional GitHub Pages snapshot built from an allowlist.
- **Forkable.** Every part is a module; sources are plugins.

## How it fits together

```text
MusicBee ── MBXHub ─┐
Navidrome ─ DB ─────┤
ListenBrainz ───────┼─→ source adapters ─→ canonical tracks + plays ─→ analytics ─→ web app
Last.fm ────────────┤                                                        │
CSV / custom ───────┘                                                        ├─→ local API
                                                                             └─→ static snapshot
```

## Quick start

### Requirements

- Python 3.11+
- Node 20+
- At least one source. No source is mandatory; see
  [docs/SOURCES.md](docs/SOURCES.md).

### Install

```bash
git clone https://github.com/AFarHitman7/musestat.git
cd musestat
python -m pip install -e ".[dev]"
cd web
npm install
npm run build
cd ..
```

### Configure

Copy `config.example.toml` to the config location:

- Windows: `%LOCALAPPDATA%\MuseStat\config.toml`
- Linux/macOS: `~/.local/share/musestat/config.toml`

Keep only the `[[sources]]` blocks you need. Every source has an `id`, a `type`,
a label, a color, and adapter options.

```toml
[[sources]]
id = "laptop"
type = "mbxhub"
label = "MusicBee"
color = "#131312"
[sources.options]
base_url = "http://127.0.0.1:8080"
recent_days = 365

[[sources]]
id = "phone"
type = "navidrome_db"
label = "Navidrome"
color = "#d4472b"
[sources.options]
db_path = "C:/path/to/navidrome.db"
user = "" # empty = account with the most scrobbles
```

### Run

```bash
musestat init
musestat doctor
musestat sync
musestat serve
```

Open <http://127.0.0.1:8765>.

If the command is not on `PATH`, use `python -m musestat`.

## Supported sources

| Type | What it reads | Best for |
| --- | --- | --- |
| `mbxhub` | MusicBee MBXHub REST API | MusicBee on Windows |
| `navidrome_db` | Navidrome 0.59+ SQLite history | Local Navidrome |
| `listenbrainz` | ListenBrainz listens | Any player that scrobbles there |
| `lastfm` | Last.fm recent tracks | Any player that scrobbles there |
| `csv` | `played_at`, `title`, `artist`, … | Exports, archives, custom tools |

**Use one source per device.** Connecting the same laptop through both MBXHub and
a scrobbler counts the same plays twice. The full adapter contract, options, and
plugin guide are in [docs/SOURCES.md](docs/SOURCES.md).

## Commands

```bash
musestat init                 # config + database
musestat doctor               # source health and build checks
musestat sync                 # import all configured sources
musestat sync --source phone  # one source id
musestat serve                # dashboard on 127.0.0.1:8765
musestat status               # per-source coverage and last sync
musestat daily                # sync + build + publish
musestat publish --dry-run    # preview the static snapshot
musestat publish              # build/commit/push
musestat compare --file playlist.txt
musestat compare --text "Artist - Track"   # one per line in a quoted block
musestat compare --url "https://listenbrainz.org/user/name/"
musestat backup --keep 14
musestat install-task         # Windows Task Scheduler
musestat uninstall-task
```

## Counting rules

- History sources import dated plays. Re-importing is idempotent.
- Repeated listens with one timestamp are preserved by occurrence count and marked
  ambiguous. They count, but are excluded from the hour heatmap.
- Sources that expose lifetime counts without dates (MBXHub) keep a recoverable
  last-play anchor and store the remainder as undated **earlier** plays. Earlier
  plays appear only in all-time rankings.
- Identity matching joins the same recording across sources using MusicBrainz
  IDs, artist/title, and duration.
- A broken source does not stop the others; its last good data remains.

## Publishing

The publish job builds a separate static checkout from `web/dist`, writes
aggregate JSON, validates the file list, commits, and optionally pushes. It
refuses databases, logs, configs, source maps, private fields, and local paths.

See [docs/PUBLISHING.md](docs/PUBLISHING.md) for GitHub Pages, scheduling, and
privacy details. The default is no remote; publishing is opt-in.

## Privacy

- Raw events, source options, paths, tokens, and the database stay in the data
  directory.
- Only the generated snapshot leaves the machine.
- Publishing is allowlisted and validated.
- A public snapshot contains track/artist/album names, play counts, and recent
  plays. The `compare.json` index enables playlist matching. Remove it if that is
  too much disclosure.

## Project layout

```text
src/musestat/
  sources/
    adapters.py    adapters + registry
    store.py       shared track/play persistence
    base.py        SourceTrack, SourcePlay, SyncResult
  config.py        [[sources]] config + legacy fallback
  sync.py          per-source run lifecycle
  identity.py      canonical track matching
  analytics.py     ranges, rankings, streaks, Wrapped
  compare.py       playlist and profile matching
  publish.py       allowlisted static snapshot + Git
  api.py           local dashboard API
  cli.py           commands
web/               single-page dashboard (Vite + TypeScript)
tests/             adapter, analytics, compare, publish tests
docs/              architecture, sources, setup, publishing
scripts/windows/   Task Scheduler install/remove
```

More documentation:

- [Architecture and data model](docs/ARCHITECTURE.md)
- [Sources and adapter plugins](docs/SOURCES.md)
- [Setup and runbook](docs/SETUP.md)
- [Publishing](docs/PUBLISHING.md)
- [Contributing](CONTRIBUTING.md)

## Limitations

- There is no universal local-player history API. Capture requires a local API,
  a server history database, outgoing scrobbles, or a file export.
- MusicBee lifetime counts cannot be fully dated; only the last-play anchor is
  recoverable.
- Navidrome history starts at 0.59 and only includes submitted scrobbles.
- ListenBrainz/Last.fm imports are paginated; use an export + CSV for a full
  archive.
- Spotify playlist contents are restricted to owned/collaborative playlists.
  Paste or export a track list instead.
- The Windows Task Scheduler scripts are Windows-specific; the engine and web app
  run on Linux/macOS too.

## License

MIT. See [LICENSE](LICENSE).
