# Publishing

Publishing is optional. MuseStat works as a local dashboard without any Git
remote.

## What gets built

`musestat publish`:

1. copies `web/dist` into a staging directory,
2. writes `data/index.json`, per-range dashboard JSON, Wrapped JSON, and
   `compare.json`,
3. adds a static marker to `index.html` so the page does not probe the API,
4. validates the staged files,
5. swaps the publish checkout, preserving `.git`,
6. commits and (if configured) pushes.

The publish checkout is a separate directory. Never publish from the source
repository.

## Configuration

```toml
[publish]
directory = ""                 # empty = <data dir>/publish
remote = ""                    # empty = build + commit locally only
branch = "main"
include_recent_days = 30
include_recent_plays = 20
```

Initialize a remote once:

```bash
musestat publish --init
```

Then either run it manually or schedule it.

## GitHub Pages

For a public site:

1. Create a repository for the snapshot only.
2. Set `publish.remote` to that repository.
3. Run `musestat publish --init`.
4. In GitHub, enable Pages from the `main` branch root.
5. Confirm the generated `index.html` and `data/` files are served.

Pages builds from every push. A daily commit from the scheduled task triggers a
new build automatically.

A snapshot repository can be public while the code repository is separate. Keep
the analytics database and source configuration out of both repositories.

## Scheduling

On Windows, `musestat install-task` registers:

- sync every 15 minutes,
- publish daily at 23:50,
- a dashboard watchdog,
- a Startup shortcut for the dashboard.

On Linux/macOS, use cron or systemd with the same commands:

```cron
*/15 * * * * cd /path/to/musestat && python -m musestat sync >/dev/null 2>&1
50 23 * * * cd /path/to/musestat && python -m musestat daily
```

Set a timezone that matches your listening day. Run `musestat daily` instead of
`publish` if you want the snapshot to sync sources first.

## Privacy and validation

The public snapshot can contain track/artist/album names, play counts, recent
plays, and the library index used for playlist matching. It does not contain the
database, source options, paths, account names, or tokens.

`publish` refuses:

- `.db`, `.sqlite`, `.log`, `.toml`, `.env`, source maps;
- JSON fields such as `path`, `raw`, `source_id`, `db_path`, `base_url`, tokens;
- values that look like local filesystem paths.

If you want less disclosure, remove `compare.json` from the staging step or limit
the track list in `build_compare_index`. The public compare tool then loses the
“not played yet” distinction.

## Recovery

- If a source fails, `daily` still publishes when at least one source succeeds;
  the failed source keeps its last good data.
- If both sources fail, publishing is skipped and the last snapshot stays live.
- If the publish checkout is lost, recreate it with `musestat publish --init`.
- If a push fails, the local commit remains; push manually after fixing
  credentials.

For a private view, use the local dashboard or expose it only to a tailnet with
Tailscale Serve. Never expose the local API directly to the public internet.
