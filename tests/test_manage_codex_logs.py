import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "manage_codex_logs.py"


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    cur = con.cursor()
    cur.execute("CREATE TABLE logs (level TEXT, message TEXT)")
    cur.executemany(
        "INSERT INTO logs(level, message) VALUES (?, ?)",
        [
            ("TRACE", "trace one"),
            ("TRACE", "trace two"),
            ("TRACE", "trace three"),
            ("INFO", "info one"),
            ("INFO", "info two"),
            ("ERROR", "error one"),
        ],
    )
    con.commit()
    con.close()


def run_script(db_path: Path, *args: str) -> dict:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(db_path), "--json", *args],
        check=True,
        text=True,
        capture_output=True,
    )
    return json.loads(result.stdout)


def query_counts(db_path: Path) -> dict:
    con = sqlite3.connect(db_path)
    rows = con.execute(
        "SELECT level, COUNT(*) FROM logs GROUP BY level ORDER BY level"
    ).fetchall()
    con.close()
    return dict(rows)


def trigger_exists(db_path: Path) -> bool:
    con = sqlite3.connect(db_path)
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='trigger' "
        "AND name='block_trace_log_inserts'"
    ).fetchone()
    con.close()
    return row is not None


class ManageCodexLogsTests(unittest.TestCase):
    def test_dry_run_reports_level_percentages_without_modifying_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "logs_2.sqlite"
            make_db(db_path)

            report = run_script(db_path)

            self.assertEqual(report["mode"], "dry-run")
            self.assertEqual(report["before"]["total_rows"], 6)
            self.assertEqual(report["before"]["levels"]["TRACE"]["count"], 3)
            self.assertEqual(report["before"]["levels"]["TRACE"]["pct"], 50.0)
            self.assertEqual(report["recommended_action"], "review")
            self.assertEqual(query_counts(db_path), {"ERROR": 1, "INFO": 2, "TRACE": 3})
            self.assertFalse(trigger_exists(db_path))

    def test_apply_deletes_trace_installs_trigger_and_keeps_non_trace_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "logs_2.sqlite"
            make_db(db_path)

            report = run_script(db_path, "--apply")

            self.assertEqual(report["mode"], "apply")
            self.assertEqual(report["deleted_trace_rows"], 3)
            self.assertEqual(report["after"]["levels"].get("TRACE", {"count": 0})["count"], 0)
            self.assertTrue(report["trigger_exists"])
            self.assertEqual(query_counts(db_path), {"ERROR": 1, "INFO": 2})

            con = sqlite3.connect(db_path)
            cur = con.cursor()
            cur.execute("INSERT INTO logs(level, message) VALUES ('TRACE', 'blocked')")
            cur.execute("INSERT INTO logs(level, message) VALUES ('INFO', 'allowed')")
            con.commit()
            rows = cur.execute(
                "SELECT level, COUNT(*) FROM logs GROUP BY level ORDER BY level"
            ).fetchall()
            con.close()

            self.assertEqual(dict(rows), {"ERROR": 1, "INFO": 3})


if __name__ == "__main__":
    unittest.main()
