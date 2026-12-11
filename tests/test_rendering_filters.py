"""Rendering + filters regression tests."""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "NZ-Jobs-Dashboard/app"))

import app  # noqa
import pandas as pd  # noqa


class TestRendering(unittest.TestCase):
    def test_app_main_renders(self):
        app.main()  # no exception

    def test_render_functions(self):
        app.render_header(); app.render_footer(); app.inject_custom_css()
        df = app.load_data(str(app.DATA_PATH), app.DATA_PATH.stat().st_mtime)
        app.render_overview(df, "x"); app.render_explorer(df); app.render_discovery(df); app.render_tracker(); app.render_reporting(pd.DataFrame()); app.render_automation(pd.DataFrame())

    def test_filters_helper_what_exists(self):
        df = app.load_data(str(app.DATA_PATH), app.DATA_PATH.stat().st_mtime)
        filters = {"search_text": "", "selected_range": None, "job_groups": [], "job_types": [], "work_setups": [], "remote_values": [], "statuses": [], "sources": [], "sort_option": "Newest posted"}
        out = app.apply_filters(df, filters); self.assertGreaterEqual(len(out), 0)
        out2 = app.apply_filters(df, {**filters, "search_text": "zzzzzzz-no-such-role"}); self.assertEqual(len(out2), 0)

    def test_scores_apply_to_gold_links(self):
        # Regression: load_job_hunt_scores used to store only the raw JD URL and
        # "job:<id>", while apply_scores looked up the bare job id, so Match,
        # ATS and Recommended Fit were blank across the dashboard.
        df = app.load_data(str(app.DATA_PATH), app.DATA_PATH.stat().st_mtime)
        scores = app.load_job_hunt_scores()
        if not scores:
            self.skipTest("no scores.json")
        out = app.apply_scores(df, scores)
        for col in ["Match Score", "ATS Score", "Recommended Fit", "Freshness Score"]:
            self.assertIn(col, out.columns)
        self.assertGreater(out["Match Score"].notna().sum(), 0, "no gold role matched a score")
        self.assertGreater(out["ATS Score"].notna().sum(), 0, "no gold role matched an ATS score")
        self.assertEqual(out["Freshness Score"].notna().sum(), len(out), "freshness should cover every row")


class TestTrackerFilters(unittest.TestCase):
    def test_tracker_sheets(self):
        if not app.JOB_HUNT_TRACKER_PATH.exists():
            self.skipTest("tracker not built")
        master = app._load_sheet("Applications")
        self.assertFalse(master.empty)
        enriched = app._add_recommendation(app._enrich_tracker(master))
        self.assertIn("Match Score", enriched.columns); self.assertIn("ATS Score", enriched.columns); self.assertIn("Freshness Score", enriched.columns); self.assertIn("Priority Score", enriched.columns); self.assertIn("Company", enriched.columns); self.assertIn("Date Posted", enriched.columns); self.assertIn("Date Closing", enriched.columns); self.assertIn("Company Size Rating", enriched.columns); self.assertIn("Match Skills", enriched.columns); self.assertIn("Missing Skills", enriched.columns); self.assertIn("Salary Min", enriched.columns); self.assertIn("Seniority Level", enriched.columns)
