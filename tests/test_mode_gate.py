"""Mode-gate tests (Muse #24 P0): public build must be fail-closed.

Default mode is public: tabs exclude Discovery, personal score files are
never consulted, no empty Match/ATS columns are added, and verdict gates
are pure/deterministic. Local mode is an explicit opt-in only.
"""

import os
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "NZ-Jobs-Dashboard" / "app"))
os.environ.pop("NZ_JOBS_MODE", None)
import app  # noqa: E402


class TestModeGate(unittest.TestCase):
    def test_default_mode_is_public_fail_closed(self):
        self.assertTrue(app.PUBLIC_MODE)
        self.assertEqual(app.APP_MODE, "public")

    def test_public_tabs_exclude_discovery(self):
        labels = app.public_tab_labels()
        self.assertEqual(labels, ["Decide", "Score a role", "Market", "Methods & proof"])
        self.assertNotIn("Discovery", labels)

    def test_apply_scores_without_scores_adds_no_match_columns(self):
        df = pd.DataFrame({
            "Job Title": ["Analyst"],
            "Application Link": ["https://example.com/job/1"],
            "Date Posted": pd.to_datetime(["2026-12-01"]),
        })
        out = app.apply_scores(df, {})
        self.assertNotIn("Match Score", out.columns)
        self.assertNotIn("ATS Score", out.columns)
        self.assertNotIn("Recommended Fit", out.columns)
        self.assertIn("Freshness Score", out.columns)

    def test_decide_verdict_gates(self):
        self.assertEqual(app.decide_verdict(70, 80, True), "Apply now")
        self.assertEqual(app.decide_verdict(70, 60, True), "Decide")
        self.assertEqual(app.decide_verdict(90, 90, False), "Skip")
        self.assertEqual(app.decide_verdict(None, None, True), "Skip")
        self.assertEqual(app.decide_verdict(30, 90, True), "Skip")


if __name__ == "__main__":
    unittest.main()
