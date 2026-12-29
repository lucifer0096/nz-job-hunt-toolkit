"""Muse #16: ingest dedupe + JD-text extraction (synthetic fixtures only)."""
import sys
import unittest
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "NZ-Jobs-Dashboard/scripts"))
sys.path.insert(0, str(REPO / "NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts"))

import browser_sources as bs  # noqa
import sync_nz_jobs as sync


RAW = [
    {"title": "Data Analyst", "company": "Acme", "source": "seek", "apply_url": "https://www.seek.co.nz/job/111",
     "employment_type": "Full-time", "workplace_type": "", "is_remote": "", "posted_at": "2026-12-20",
     "close_time": "", "status": "Active", "country": "New Zealand"},
    {"title": "Data Analyst", "company": "Acme", "source": "linkedin", "apply_url": "https://www.linkedin.com/jobs/view/999",
     "employment_type": "", "workplace_type": "", "is_remote": "", "posted_at": "2026-12-21",
     "close_time": "", "status": "Active", "country": "New Zealand"},
    {"title": "Policy Analyst", "company": "Beta", "source": "govt", "apply_url": "https://jobs.govt.nz/jobtools/x",
     "employment_type": "Full-time", "workplace_type": "Hybrid", "is_remote": "", "posted_at": "2026-12-22",
     "close_time": "", "status": "Active", "country": "New Zealand"},
]


class TestClassifyWorkSetup(unittest.TestCase):
    def test_remote(self):
        self.assertEqual(bs.classify_work_setup("Fully remote role, work from home"), "Remote")

    def test_hybrid_wins_over_remote_mention(self):
        self.assertEqual(bs.classify_work_setup("Hybrid: 2 days remote, 3 days in office"), "Hybrid")

    def test_on_site(self):
        self.assertEqual(bs.classify_work_setup("Office-based role in Wellington HQ"), "On-site")

    def test_unstated_returns_empty(self):
        self.assertEqual(bs.classify_work_setup("Great team. Immediate start."), "")
        self.assertEqual(bs.classify_work_setup(""), "")


class TestIngestDedupe(unittest.TestCase):
    def test_cross_board_repeat_collapses_with_sources_preserved(self):
        out = sync.build_analyst_roles(pd.DataFrame(RAW))
        self.assertEqual(len(out), 2)
        acme = out[out["Company"] == "Acme"]
        self.assertEqual(len(acme), 1)
        self.assertIn("seek", str(acme.iloc[0]["Duplicate Sources"]).lower())
        self.assertIn("linkedin", str(acme.iloc[0]["Duplicate Sources"]).lower())
        # Existing dedupe_jobs semantics: Duplicate Count = total boards the
        # role appeared on (kept row + collapsed repeats).
        self.assertEqual(int(acme.iloc[0]["Duplicate Count"]), 2)

    def test_jd_enrichment_fills_work_setup_only_when_stated(self):
        jd = {
            "https://www.seek.co.nz/job/111": {
                "url": "https://www.seek.co.nz/job/111",
                "text": "This is a hybrid role: two days in our Auckland office.",
                "location": "Auckland",
                "salary": "NZD 90,000 - 110,000",
            }
        }
        out = sync.build_analyst_roles(pd.DataFrame(RAW), jd_records=jd)
        acme = out[out["Company"] == "Acme"].iloc[0]
        self.assertEqual(acme["Work Setup"], "Hybrid")
        self.assertEqual(acme["Remote"], "No")
        self.assertEqual(acme["Location"], "Auckland")
        self.assertEqual(acme["Salary"], "NZD 90,000 - 110,000")
        # No JD record -> stays honest Unknown, blanks stay blank.
        beta = out[out["Company"] == "Beta"].iloc[0]
        self.assertEqual(beta["Work Setup"], "Hybrid")  # stated by source
        self.assertEqual(beta["Salary"], "")

    def test_without_jd_records_unknown_stays_unknown(self):
        out = sync.build_analyst_roles(pd.DataFrame(RAW))
        acme = out[out["Company"] == "Acme"].iloc[0]
        self.assertEqual(acme["Work Setup"], "Unknown")
        self.assertEqual(acme["Location"], "")
        self.assertEqual(acme["Salary"], "")


if __name__ == "__main__":
    unittest.main()
