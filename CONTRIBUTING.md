# Contributing

MuseStat is a small, local-first Python + TypeScript project. Contributions are
welcome, especially source adapters and documentation.

## Development setup

```bash
python -m pip install -e ".[dev]"
cd web
npm install
npm run build
cd ..
python -m pytest -q
```

The API serves `web/dist`; Vite dev mode proxies `/api` to
`http://127.0.0.1:8765`.

## What each layer owns

- `sources/adapters.py` — capture and health checks only.
- `sources/store.py` — shared persistence helpers. Adapters should use these
  rather than writing their own SQL.
- `identity.py` — canonical recordings across sources.
- `analytics.py` — ranges, rankings, streaks, yearly recap.
- `publish.py` — static snapshot generation and Git.
- `web/` — the dashboard. It must consume source metadata from the API, never
  hardcode source labels or colors.

## Adding a source adapter

1. Extend `SourceAdapter` in `src/musestat/sources/adapters.py`.
2. Set a unique `type`, and implement `doctor()` and `sync()`.
3. Use `store.ensure_source_track()` and `store.add_group()` /
   `store.add_plays()`.
4. Register the class in `ADAPTERS` or call `register_adapter(MyAdapter)`.
5. Add options and behavior notes to `docs/SOURCES.md`.
6. Add a fixture test that proves:
   - the first import adds the expected plays,
   - the second import adds zero,
   - repeated timestamps are preserved,
   - malformed input fails without corrupting the ledger.

## Tests and checks

```bash
python -m pytest -q
cd web && npm run build
```

There is no enforced formatter; match the surrounding style. Keep public APIs
typed and avoid adding source-specific branches to analytics or the frontend.

## Pull requests

- Describe the source/system the change targets.
- Include the exact verification commands you ran.
- Do not commit databases, logs, personal listening histories, credentials, or
  generated publish output.
- For a capture change, explain how duplicate and offline plays behave.
