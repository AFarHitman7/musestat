# MuseStat setup and runbook

## 1. Prerequisites

- Windows, Linux, or macOS with Python 3.11+ and Node 20+.
- At least one configured source. The reference setup uses MusicBee with the
  [MBXHub](https://mbxhub.com/) plugin and Navidrome 0.59+ with scrobble history.
  Other players can use ListenBrainz, Last.fm, or a CSV export. See
  [SOURCES.md](SOURCES.md).
- Git and an authenticated GitHub CLI for the daily push.

## 2. First run

```powershell
cd musestat
python -m pip install -e ".[dev]"
musestat init
musestat doctor
musestat sync
cd web; npm install; npm run build; cd ..
musestat serve
```

Open <http://127.0.0.1:8765>.

`init` creates `%LOCALAPPDATA%\MuseStat\config.toml` and the SQLite ledger. If a
`navidrome_db` source is configured, it also detects the account with the most
scrobbles.

## 3. Verify capture before trusting the dashboard

1. Play one track in each configured source while online.
2. If your source supports offline repeats, play one twice offline, then reconnect.
3. Run `musestat sync` twice.
4. Run `musestat status`.

Expected: new plays appear once; the second sync reports `+0`. Offline repeats
from Symfonium may share a timestamp; they still count, and the Status page
labels them ambiguous. Inspect the raw ledger with:

```powershell
python -c "import sqlite3,os; c=sqlite3.connect(os.path.expandvars(r'%LOCALAPPDATA%\MuseStat\musestat.db')); print(c.execute('select source,count(*) from plays group by source').fetchall())"
```

## 4. Configuration

`%LOCALAPPDATA%\MuseStat\config.toml`:

```toml
[general]
timezone = "Asia/Kolkata"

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

[server]
host = "127.0.0.1"
port = 8765

[publish]
directory = "%LOCALAPPDATA%/MuseStat/publish"
remote = "https://github.com/YOUR_NAME/YOUR_REPO.git"
branch = "main"
include_recent_days = 30
include_recent_plays = 20

[compare]
lastfm_api_key = ""
```

After changing the config, run `musestat doctor` and `musestat sync`.

## 5. Scheduled tasks

`musestat install-task` registers:

| Task | Trigger | What it does |
| --- | --- | --- |
| MuseStat Sync | every 15 min for 10 years | `musestat sync --source all` |
| MuseStat Publish | daily 23:50 | `musestat daily` (sync, validate, commit, push) |
| MuseStat Dashboard | every 6 hours | `pythonw -m musestat serve` |

A Startup-folder shortcut runs the dashboard task at sign-in. If the server is
already running, Task Scheduler ignores the duplicate instance.

All tasks use **StartWhenAvailable**, so a missed run happens when the laptop is
next available. They are registered for the current user and run only while that
user is logged on (standard Windows Task Scheduler behavior). Re-run
`musestat install-task` after changing Python or the project path.

Inspect:

```powershell
Get-ScheduledTask -TaskName "MuseStat*" | Format-Table TaskName,State
Get-ScheduledTaskInfo -TaskName "MuseStat Publish" | Format-List
Get-Content "$env:LOCALAPPDATA\MuseStat\dashboard.log" -Tail 30
```

Run a task immediately:

```powershell
Start-ScheduledTask -TaskName "MuseStat Sync"
Start-ScheduledTask -TaskName "MuseStat Publish"
Start-ScheduledTask -TaskName "MuseStat Dashboard"
```

Remove them with `musestat uninstall-task`.

## 6. Publishing and recovery

The publish path is a separate Git checkout. It is never the source project.
Each run builds a staging folder, validates it, preserves `.git`, swaps the
static files, commits, and pushes.

Manual checks:

```powershell
musestat publish --dry-run
python -c "import sys; sys.path.insert(0,'src'); from musestat.publish import validate_snapshot; from pathlib import Path; import os; print(validate_snapshot(Path(os.path.expandvars(r'%LOCALAPPDATA%\MuseStat\publish'))))"
```

If one source fails (for example, MusicBee is closed), `musestat daily` still
publishes and keeps the last good data for that source; the static source card
shows the error state. If both sources fail, it skips publishing so the last
good snapshot stays untouched. `--force` publishes even then.

If Git authentication fails, run `gh auth status` and `git -C
"$env:LOCALAPPDATA\MuseStat\publish" push`. The Windows credential manager
stores the credential for the scheduled task.

If the publish directory is lost:

```powershell
musestat publish --init
```

This initializes a new checkout, re-adds the configured remote, and pushes the
current ledger.

## 7. Backups and schema

```powershell
musestat backup --keep 14
```

Backups land in `%LOCALAPPDATA%\MuseStat\backups`. To restore, stop the
dashboard, copy the chosen backup over `musestat.db` (remove `-wal`/`-shm`
sidecars first), then start the dashboard.

The schema is created idempotently on first connection. Source imports never
delete history when a library loses a track. Identity overrides are stored in
`overrides`; insert one manually if a track is split across two rows.

## 8. GitHub Pages (optional)

If you enable Pages for the snapshot repository, the URL looks like:

<https://YOUR_USER.github.io/YOUR_SNAPSHOT_REPO/>

Pages uses the `main` branch root and `.nojekyll`. A push from the daily task
triggers a new build automatically. The site is public: it contains play
statistics, track/artist/album names, a recent-plays list, and the
`compare.json` library index used for playlist matching. It does not contain the
database, file paths, account names, or tokens.

If you want to reduce what is public, remove `data/compare.json` from the
staging step in `publish.py`; the public playlist comparison then cannot tell
"not played yet" from "not in the library."

## 9. Tailscale

The server binds to `127.0.0.1` only. To view the private dashboard on the phone:

```powershell
tailscale serve --bg 8765
tailscale serve status
```

Use the printed `*.ts.net` URL. Keep Funnel off. To stop sharing:

```powershell
tailscale serve --https=443 off
```

## 10. Troubleshooting

| Symptom | Check |
| --- | --- |
| An MBXHub source is unreachable | MusicBee is running; MBXHub REST is enabled; `http://127.0.0.1:8080/ping` |
| A `navidrome_db` source says database not found | `db_path` in the source options; the data folder is mounted locally |
| A scrobble source stops changing | Play reporting in that app; scrobbling is enabled; provider credentials are current |
| A CSV source imports nothing | Required columns `played_at`, `title`, `artist`; valid timestamps |
| Dashboard port in use | `netstat -ano | findstr :8765`; stop the other process or change `server.port` |
| Scheduled task returns 1 | Run the command manually from the project folder; check `dashboard.log` |
| Git push asks for credentials | `gh auth status`; run `git push` once interactively in the publish checkout |
| Snapshot validation fails | Read the error; it names the forbidden file/field. Do not weaken the allowlist without understanding the exposure |

## 11. Tests

```powershell
python -m pytest -q
cd web; npm run build
```

The suite covers idempotent imports, same-timestamp offline repeats, legacy
separation, timezone boundaries, heatmap exclusion, playlist/profile matching,
snapshot validation, and Git publishing to a local bare remote.
