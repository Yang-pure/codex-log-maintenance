#!/usr/bin/env python3
import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path


TRIGGER_NAME = "block_trace_log_inserts"
DEFAULT_DB = Path.home() / ".codex" / "logs_2.sqlite"


def file_size(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


def open_db(path: Path, read_only: bool = False) -> sqlite3.Connection:
    if read_only:
        uri = "file:" + path.resolve().as_posix() + "?mode=ro"
        return sqlite3.connect(uri, uri=True, timeout=30)
    return sqlite3.connect(path, timeout=30)


def ensure_logs_schema(con: sqlite3.Connection) -> None:
    table = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='logs'"
    ).fetchone()
    if table is None:
        raise RuntimeError("logs table not found")

    columns = {row[1] for row in con.execute("PRAGMA table_info(logs)").fetchall()}
    if "level" not in columns:
        raise RuntimeError("logs.level column not found")


def trigger_exists(con: sqlite3.Connection) -> bool:
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name=?",
        (TRIGGER_NAME,),
    ).fetchone()
    return row is not None


def collect_snapshot(path: Path) -> dict:
    con = open_db(path, read_only=True)
    try:
        ensure_logs_schema(con)
        total_rows = con.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
        rows = con.execute(
            "SELECT level, COUNT(*) FROM logs GROUP BY level ORDER BY COUNT(*) DESC"
        ).fetchall()
        levels = {}
        for level, count in rows:
            label = "NULL" if level is None else str(level)
            pct = round((count * 100.0 / total_rows) if total_rows else 0.0, 2)
            levels[label] = {"count": count, "pct": pct}
        return {
            "path": str(path),
            "main_bytes": file_size(path),
            "wal_bytes": file_size(Path(str(path) + "-wal")),
            "shm_bytes": file_size(Path(str(path) + "-shm")),
            "total_rows": total_rows,
            "levels": levels,
            "trigger_exists": trigger_exists(con),
        }
    finally:
        con.close()


def sample_growth(path: Path, count: int, delay: float) -> dict:
    samples = []
    for index in range(count):
        snap = collect_snapshot(path)
        samples.append(
            {
                "index": index + 1,
                "main_bytes": snap["main_bytes"],
                "wal_bytes": snap["wal_bytes"],
                "total_rows": snap["total_rows"],
                "trace_rows": snap["levels"].get("TRACE", {"count": 0})["count"],
            }
        )
        if index < count - 1:
            time.sleep(delay)

    first = samples[0]
    last = samples[-1]
    return {
        "samples": samples,
        "main_bytes_delta": last["main_bytes"] - first["main_bytes"],
        "wal_bytes_delta": last["wal_bytes"] - first["wal_bytes"],
        "total_rows_delta": last["total_rows"] - first["total_rows"],
        "trace_rows_delta": last["trace_rows"] - first["trace_rows"],
    }


def recommend(snapshot: dict, growth: dict, review_threshold: float, dominant_threshold: float) -> str:
    trace = snapshot["levels"].get("TRACE", {"count": 0, "pct": 0.0})
    growing = (
        growth["main_bytes_delta"] > 0
        or growth["wal_bytes_delta"] > 0
        or growth["total_rows_delta"] > 0
    )

    if trace["pct"] >= dominant_threshold and growing:
        return "apply"
    if trace["count"] > 0 and trace["pct"] >= review_threshold:
        return "review"
    if growing:
        return "monitor"
    return "none"


def apply_cleanup(path: Path, vacuum: bool) -> dict:
    before = collect_snapshot(path)
    con = open_db(path)
    try:
        con.execute("PRAGMA busy_timeout = 30000")
        ensure_logs_schema(con)
        con.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS {TRIGGER_NAME}
            BEFORE INSERT ON logs
            WHEN NEW.level = 'TRACE'
            BEGIN
              SELECT RAISE(IGNORE);
            END;
            """
        )
        cur = con.execute("DELETE FROM logs WHERE level = 'TRACE'")
        deleted = cur.rowcount
        con.commit()

        if vacuum:
            con.execute("VACUUM")

        checkpoint = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    finally:
        con.close()

    after = collect_snapshot(path)
    return {
        "mode": "apply",
        "before": before,
        "after": after,
        "deleted_trace_rows": deleted,
        "trigger_exists": after["trigger_exists"],
        "checkpoint": checkpoint,
    }


def print_text(report: dict) -> None:
    before = report["before"]
    print(f"database: {before['path']}")
    print(f"mode: {report['mode']}")
    print(
        "size: "
        f"main={before['main_bytes']} wal={before['wal_bytes']} shm={before['shm_bytes']}"
    )
    print(f"total rows: {before['total_rows']}")
    for level, stat in before["levels"].items():
        print(f"{level}: {stat['count']} ({stat['pct']:.2f}%)")

    if report["mode"] == "dry-run":
        print(f"recommended action: {report['recommended_action']}")
        return

    after = report["after"]
    print(f"deleted TRACE rows: {report['deleted_trace_rows']}")
    print(
        "after size: "
        f"main={after['main_bytes']} wal={after['wal_bytes']} shm={after['shm_bytes']}"
    )
    print(f"trigger exists: {report['trigger_exists']}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Diagnose and optionally clean Codex logs_2.sqlite TRACE growth."
    )
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path to logs_2.sqlite")
    parser.add_argument("--apply", action="store_true", help="Delete TRACE rows and block future TRACE inserts")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    parser.add_argument("--no-vacuum", action="store_true", help="Skip VACUUM during --apply")
    parser.add_argument("--sample-count", type=int, default=1, help="Number of growth samples to collect")
    parser.add_argument("--sample-delay", type=float, default=5.0, help="Seconds between growth samples")
    parser.add_argument("--review-threshold", type=float, default=50.0, help="TRACE percentage that deserves review")
    parser.add_argument("--dominant-threshold", type=float, default=80.0, help="TRACE percentage treated as dominant")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    db_path = Path(os.path.expanduser(args.db))
    if not db_path.exists():
        print(f"database not found: {db_path}", file=sys.stderr)
        return 2

    try:
        if args.apply:
            report = apply_cleanup(db_path, vacuum=not args.no_vacuum)
        else:
            before = collect_snapshot(db_path)
            growth = sample_growth(db_path, max(1, args.sample_count), args.sample_delay)
            report = {
                "mode": "dry-run",
                "before": before,
                "growth": growth,
                "recommended_action": recommend(
                    before,
                    growth,
                    args.review_threshold,
                    args.dominant_threshold,
                ),
            }
    except (RuntimeError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print_text(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
