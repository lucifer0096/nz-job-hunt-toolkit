"""Muse #20: freshness SLA check (synthetic parquet fixtures only)."""
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "NZ-Jobs-Dashboard/scripts"))

import freshness_check as fc

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def gold(rows):
    return pd.DataFrame({"Date Posted": rows, "Job Title": ["x"] * len(rows)})


class TestEvaluate(unittest.TestCase):
    def test_fresh_within_48h(self):
        ok, msgs = fc.evaluate(
            gold(["2026-12-28 09:00"]), pd.Timestamp("2026-12-29 06:00", tz="UTC"),
            None, NOW, threshold_hours=48,
        )
        self.assertTrue(ok, msgs)

    def test_stale_latest_posted(self):
        ok, msgs = fc.evaluate(
            gold(["2026-12-20 09:00"]), pd.Timestamp("2026-12-29 06:00", tz="UTC"),
            None, NOW, threshold_hours=48,
        )
        self.assertFalse(ok)
        self.assertTrue(any("latest Date Posted" in m for m in msgs))

    def test_stale_sync_marker_via_mtime(self):
        old_mtime = (NOW - pd.Timedelta(days=4)).timestamp()
        ok, msgs = fc.evaluate(
            gold(["2026-12-29 01:00"]), None, old_mtime, NOW, threshold_hours=48,
        )
        self.assertFalse(ok)
        self.assertTrue(any("sync marker" in m for m in msgs))

    def test_missing_dates_is_stale(self):
        ok, _ = fc.evaluate(gold([None]), None, None, NOW, threshold_hours=48)
        self.assertFalse(ok)


class TestCli(unittest.TestCase):
    def _run(self, gold_df, now):
        with tempfile.TemporaryDirectory() as tmp:
            gold_path = Path(tmp) / "gold.parquet"
            gold_df.to_parquet(gold_path, index=False)
            proc = subprocess.run(
                [sys.executable, str(REPO / "NZ-Jobs-Dashboard/scripts/freshness_check.py"),
                 "--gold", str(gold_path), "--silver", str(Path(tmp) / "absent.parquet"),
                 "--now", now.isoformat()],
                check=False, capture_output=True, text=True, timeout=120,
            )
            return proc

    def test_cli_fresh_exits_0(self):
        # mtime is "now" (file just written) and posted is yesterday: fresh.
        proc = self._run(gold(["2026-12-28 09:00"]), NOW)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_cli_stale_exits_1(self):
        proc = self._run(gold(["2026-12-01 09:00"]), NOW)
        # mtime is current but latest posted is 28 days old -> stale.
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
