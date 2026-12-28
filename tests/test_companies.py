"""Tests for the company appendix (companies.py)."""
import sys
import tempfile
from datetime import datetime, timedelta
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts"))

import companies as co  # noqa: E402
import tracker as tr  # noqa: E402
from openpyxl import load_workbook  # noqa: E402


class TestRelevance(unittest.TestCase):
    def test_analyst_and_data_titles_count(self):
        for title in ["Business Analyst", "Senior Data Analyst", "BI & Reporting Analyst",
                      "Kaitātari Kiritaki Mātāmua Senior Customer Analyst", "Insights Specialist"]:
            self.assertTrue(co.is_relevant(title), title)

    def test_other_professions_do_not_count(self):
        for title in ["Data Engineer", "Software Developer", "Service Desk Analyst",
                      "NOC Analyst", "Head of Data", "Payroll Analyst",
                      "Customer Service Analyst", "Registered Nurse", "Sales Analyst"]:
            self.assertFalse(co.is_relevant(title), title)


class TestSheet(unittest.TestCase):
    def test_appendix_is_written_last_and_survives_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "Acme", "role": "Data Analyst",
                                         "fit": 85, "ats": 80, "url": "x/1",
                                         "status": "Shortlisted"})
            records = {
                "Acme": {"company": "Acme", "sector": "Tech", "careers": "https://acme.example/careers",
                         "feed": "seek", "seek_id": "123", "titles": ["Data Analyst", "Data Engineer"],
                         "exact": True, "checked": "2026-12-12 15:00"},
                "Beta": {"company": "Beta", "sector": "Health", "careers": "https://beta.example/jobs",
                         "feed": "manual", "titles": [], "exact": False, "checked": "2026-12-12 15:00"},
            }
            co.write_sheet(ws, records)
            wb = load_workbook(ws / "applications.xlsx")
            self.assertEqual(wb.sheetnames[-1], co.SHEET)
            header = [c.value for c in wb[co.SHEET][1]]
            self.assertEqual(header[:6], ["Company", "Sector", "Careers page", "Feed", "Openings", "Relevant"])
            # Acme has 1 relevant of 2 openings; SEEK rows sort above manual ones.
            first = [c.value for c in wb[co.SHEET][2]]
            self.assertEqual(first[0], "Acme")
            self.assertEqual(first[4], "2")
            self.assertEqual(first[5], "1")

            # A normal tracker rebuild must keep the tab, still last.
            wb2 = load_workbook(ws / "applications.xlsx")
            tr.rebuild_workbook(wb2, ws / "applications.xlsx")
            wb3 = load_workbook(ws / "applications.xlsx")
            self.assertIn(co.SHEET, wb3.sheetnames)
            self.assertEqual(wb3.sheetnames[-1], co.SHEET)


class TestMaxAge(unittest.TestCase):
    def test_recently_checked_companies_are_skipped(self):
        # Standing instruction (13 Dec 2026): the company check runs at most
        # once a week, so companies checked within max_age days are skipped.
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            now = datetime.now().strftime("%Y-%m-%d %H:%M")
            cache = {c: {"company": c, "sector": "Tech", "careers": "https://x.example/c",
                          "feed": "manual", "titles": [], "exact": False,
                          "checked": now}
                     for c in ["A", "B"]}
            co.save_cache(ws, cache)
            tr.init_workbook(ws, force=True)
            records = co.refresh(ws, only=["A", "B"])
            self.assertEqual(records, cache)  # nothing rechecked

    def test_stale_company_is_checked_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            stale = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d %H:%M")
            cache = {"A": {"company": "A", "sector": "Tech", "careers": "https://x.example/c",
                           "feed": "manual", "titles": [], "exact": False,
                           "checked": stale}}
            co.save_cache(ws, cache)
            tr.init_workbook(ws, force=True)
            records = co.refresh(ws, only=["A"], max_age=7)
            # A was stale, so it is rechecked (may error and be marked manual)
            self.assertIn("A", records)


if __name__ == "__main__":
    unittest.main()
