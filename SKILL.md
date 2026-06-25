---
name: codex-log-maintenance
description: Use when Codex needs to inspect, shrink, or control `.codex/logs_2.sqlite` growth, especially when TRACE logs dominate, WAL files expand, SQLite log levels need counting, or a trigger is needed to block future TRACE inserts.
---

# Codex Log Maintenance

## Overview

Diagnose Codex SQLite log growth before changing anything. Apply cleanup only after the evidence shows `TRACE` entries are a major source of volume or the user explicitly asks to block them.

## Workflow

1. Locate the database. Default to `~/.codex/logs_2.sqlite`; if the user supplies another path, use that exact file.
2. Run a dry diagnosis:

```bash
python scripts/manage_codex_logs.py --json
```

For a non-default path:

```bash
python scripts/manage_codex_logs.py --db /path/to/logs_2.sqlite --json
```

3. Report main/WAL/SHM sizes, total rows, and level percentages. Treat `TRACE` as suspicious when it is the largest level or at least 50% of rows. Treat it as dominant when it is 80% or more and samples show growth.
4. If growth needs confirmation, sample briefly:

```bash
python scripts/manage_codex_logs.py --sample-count 3 --sample-delay 5 --json
```

5. Apply cleanup only when requested or clearly warranted:

```bash
python scripts/manage_codex_logs.py --apply --json
```

The apply mode creates `block_trace_log_inserts`, deletes existing `TRACE` rows, runs `VACUUM`, and truncates WAL with `PRAGMA wal_checkpoint(TRUNCATE)`.

## Safety Rules

- Do not run `--apply` on arbitrary SQLite databases. The target must contain a `logs` table with a `level` column and be intended for Codex logs.
- Preserve `DEBUG`, `INFO`, `WARN`, and `ERROR` records.
- If the database is locked, stop and report the lock instead of forcing deletion.
- If the user only asks for statistics, run dry diagnosis and do not modify the database.
- If `sqlite3` CLI is unavailable, use the bundled Python script or Python's standard `sqlite3` module.

## Verification

After applying cleanup, verify all of these:

```bash
python scripts/manage_codex_logs.py --json
python -m unittest discover -s tests -v
```

Expected post-cleanup signs:

- `TRACE` count is `0`.
- `block_trace_log_inserts` exists.
- Main database size is smaller after `VACUUM`.
- WAL size is `0` or no longer growing after checkpoint.

## Common Mistakes

| Mistake | Correction |
|---|---|
| Deleting all low-level logs | Delete only exact `level = 'TRACE'`. |
| Calling cleanup without evidence | Dry-run first and show level percentages. |
| Assuming the SQLite CLI exists | Use the Python script when `sqlite3` is missing. |
| Forgetting WAL size | Check `logs_2.sqlite-wal` as well as the main file. |
