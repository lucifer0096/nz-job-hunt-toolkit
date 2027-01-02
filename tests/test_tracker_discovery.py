"""Tracker + discovery tests."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts"))

import tracker as tr  # noqa
import discovery as d  # noqa
import fetch_jd as fj  # noqa
import pandas as pd  # noqa

PROFILE = {"skills": ["SQL","Python","Excel","Power BI"], "seniority": "senior", "target_titles": ["Data Analyst"], "years_experience":5, "salary_min":80000, "salary_max":100000, "location":"Auckland", "work_rights":"citizen", "summary":"x", "experience":[], "projects":[]}


class TestTracker(unittest.TestCase):
    def test_schema_and_rebuild(self):
        from datetime import date, timedelta
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "Acme", "role": "Data Analyst", "fit": 85, "ats": 80, "url": "x/1", "status": "Shortlisted", "notes": "n", "date_posted": "2026-12-01", "date_closing": (date.today() + timedelta(days=30)).isoformat()})
            tr.add_row(ws, "Shortlist", {"company": "Beta", "role": "Business Analyst", "fit": 50, "ats": 55, "url": "x/2", "status": "Shortlisted"})
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            headers = [c.value for c in wb["Applications"][1]]
            for req in ["Date","Company","Job Title","Source","Job URL","Location","Work Mode","Match Score","Status","Notes","ATS Score","Date Posted","Date Closing","Freshness Score","Priority Score","Eligibility","Experience Fit","Salary Band"]:
                self.assertIn(req, headers, req)
            self.assertIn("Filtered", wb.sheetnames)
            # Filtered includes only matching row
            filtered_rows = list(wb["Filtered"].iter_rows(min_row=2, values_only=True))
            self.assertEqual(len(filtered_rows), 1)
            self.assertEqual(filtered_rows[0][1], "Acme")
            # Not Fit holds the below-threshold complement (Beta: 50/55)
            self.assertIn("Not Fit", wb.sheetnames)
            self.assertNotIn("Needs User Input", wb.sheetnames)
            not_fit_rows = [r for r in wb["Not Fit"].iter_rows(min_row=2, values_only=True) if any(r)]
            self.assertEqual([r[1] for r in not_fit_rows], ["Beta"])

    def test_applied_status_lands_in_submitted_sheet(self):
        # "Applied" (app status wording) must rebuild into the Submitted group sheet.
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "Basketball New Zealand", "role": "Data & Insights Analyst", "fit": 78.8, "ats": 83.3, "url": "https://nz.seek.com/job/96365755", "status": "Applied", "cv_file": "Rahul-Bhaskaran-CV-Data-Insights-Analyst-Basketball-New-Zealand.docx", "cover_file": "Rahul-Bhaskaran-Data-Insights-Analyst-Basketball-New-Zealand-cover-letter.docx"})
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            submitted = [r for r in wb["Submitted"].iter_rows(min_row=2, values_only=True) if any(r)]
            self.assertEqual(len(submitted), 1)
            self.assertEqual(submitted[0][1], "Basketball New Zealand")
            self.assertEqual(submitted[0][10], "Applied")
            not_fit = [r for r in wb["Not Fit"].iter_rows(min_row=2, values_only=True) if any(r)]
            self.assertEqual([r for r in not_fit if r[4] == "https://nz.seek.com/job/96365755"], [])

    def test_applied_log_ingest_moves_role_to_submitted_idempotently(self):
        # applied-log.csv (private repo, #31): a matched role leaves Filtered
        # and lands in Submitted with log date + channel; ambiguous and
        # unknown log rows change nothing; a second rebuild is a no-op.
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "Acme", "role": "Data Analyst", "fit": 85, "ats": 80, "url": "https://example.com/job/1", "status": "Shortlisted"})
            tr.add_row(ws, "Shortlist", {"company": "DupCo", "role": "Data Analyst", "fit": 85, "ats": 80, "url": "https://example.com/job/2", "status": "Shortlisted"})
            tr.add_row(ws, "Shortlist", {"company": "DupCo", "role": "Data Analyst", "fit": 86, "ats": 81, "url": "https://example.com/job/3", "status": "Shortlisted"})
            priv = ws / "tracker-private"; priv.mkdir()
            (priv / "applied-log.csv").write_text(
                "date,company,role,channel,source_thread,notes\n"
                "2027-01-02, acme ,Data Analyst,seek,seek-sweep,\n"
                "2027-01-02,DupCo,Data Analyst,linkedin,linkedin-sweep,\n"
                "2027-01-02,GhostCo,Ghost Role,seek,seek-sweep,\n", encoding="utf-8")
            tr.rebuild_workbook(tr._open(ws)[0], ws / "applications.xlsx")
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            hdr = [c.value for c in wb["Applications"][1]]
            st, nt, dt = hdr.index("Status"), hdr.index("Notes"), hdr.index("Date")
            master = {r[4]: r for r in wb["Applications"].iter_rows(min_row=2, values_only=True) if any(r)}
            self.assertEqual(master["https://example.com/job/1"][st], "Submitted")
            self.assertIn("[applied-log]", str(master["https://example.com/job/1"][nt]))
            self.assertEqual(str(master["https://example.com/job/1"][dt])[:10], "2027-01-02")
            self.assertNotEqual(master["https://example.com/job/2"][st], "Submitted")  # ambiguous, untouched
            self.assertIn("https://example.com/job/1", [r[4] for r in wb["Submitted"].iter_rows(min_row=2, values_only=True) if any(r)])
            self.assertNotIn("https://example.com/job/1", [r[4] for r in wb["Ready (Not Submitted)"].iter_rows(min_row=2, values_only=True) if any(r)])
            tr.rebuild_workbook(tr._open(ws)[0], ws / "applications.xlsx")
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            master = {r[4]: r for r in wb["Applications"].iter_rows(min_row=2, values_only=True) if any(r)}
            self.assertEqual(str(master["https://example.com/job/1"][nt]).count("[applied-log]"), 1)
            self.assertEqual(master["https://example.com/job/1"][st], "Submitted")

    def test_fetch_jd_read_urls_accepts_repeated_url_flags(self):
        # daily_job_hunt passes every new link; repeated --url flags must
        # not collapse to only the last URL (argparse append+nargs flatten).
        from types import SimpleNamespace

        args = SimpleNamespace(url=[["https://x/1", "https://x/2"], ["https://x/3"]], urls_file=None, from_csv=None, limit=0)
        self.assertEqual(fj.read_urls(args), ["https://x/1", "https://x/2", "https://x/3"])
        args_single = SimpleNamespace(url=[["https://x/1"]], urls_file=None, from_csv=None, limit=0)
        self.assertEqual(fj.read_urls(args_single), ["https://x/1"])
        args_flat = SimpleNamespace(url=["https://x/1"], urls_file=None, from_csv=None, limit=0)
        self.assertEqual(fj.read_urls(args_flat), ["https://x/1"])

    def test_citizen_blocked_role_goes_to_not_fit_not_filtered(self):
        # Citizen/PR-only ads are not applyable on an open work visa however
        # high the scores: they belong in Not Fit, never Filtered (12 Dec 2026).
        self.assertEqual(
            tr._eligibility_gate(
                "Applicants must be New Zealand citizens or New Zealand permanent residents to apply.",
                "open_work_visa",
            ),
            "Blocked: citizen/PR only",
        )
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "jds").mkdir(parents=True)
            (ws / "jds" / "citizen.json").write_text(json.dumps({
                "url": "https://example.com/job/999",
                "text": "Applicants must be New Zealand citizens or New Zealand permanent residents to apply. Data Analyst SQL required.",
            }))
            (ws / "profile.json").write_text(json.dumps({"work_rights": "open_work_visa", "never_claim": ""}))
            tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "CitizenCo", "role": "Data Analyst", "fit": 95, "ats": 95, "url": "https://example.com/job/999", "status": "Shortlisted"})
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            filtered_companies = [r[1] for r in wb["Filtered"].iter_rows(min_row=2, values_only=True) if any(r)]
            not_fit_companies = [r[1] for r in wb["Not Fit"].iter_rows(min_row=2, values_only=True) if any(r)]
            self.assertNotIn("CitizenCo", filtered_companies)
            self.assertIn("CitizenCo", not_fit_companies)

    def test_govt_silent_workrights_flagged_check(self):
        # Most govt ads state no work-rights terms in the ad body (the
        # restriction lives in the application form): flag silence on govt
        # ads instead of a quiet Pass; private ads stay Pass (16 Dec 2026).
        silent = "Data Analyst wanted. SQL essential. Apply now."
        self.assertEqual(
            tr._eligibility_gate(silent, "open_work_visa", govt=True),
            "Check: no work-rights wording in ad",
        )
        self.assertEqual(tr._eligibility_gate(silent, "open_work_visa"), "Pass")
        ok = "You must have the legal right to work in New Zealand. SQL essential."
        self.assertEqual(tr._eligibility_gate(ok, "open_work_visa", govt=True), "Pass")
        self.assertEqual(
            tr._eligibility_gate(
                "Applicants must be New Zealand citizens or New Zealand permanent residents.",
                "open_work_visa", govt=True),
            "Blocked: citizen/PR only",
        )

    def test_rebuild_repairs_wrong_url_hyperlink_targets(self):
        # Stale hyperlink targets from row moves must be re-forced from the
        # displayed URL on rebuild, or clicks open the wrong job (22 Dec 2026).
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "Acme", "role": "Data Analyst", "fit": 85, "ats": 80, "url": "https://example.com/job/1", "status": "Shortlisted"})
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            wb["Applications"].cell(row=2, column=5).hyperlink = "https://example.com/job/999-wrong"
            wb.save(ws / "applications.xlsx")
            tr.rebuild_workbook(tr._open(ws)[0], ws / "applications.xlsx")
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            self.assertEqual(wb["Applications"].cell(row=2, column=5).hyperlink.target, "https://example.com/job/1")

    def test_parked_role_goes_to_not_fit_not_filtered(self):
        # A role Rahul rules out (status Skipped) must land in Not Fit even
        # though its scores clear the thresholds, and must leave Filtered.
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "Powerco", "role": "SAP Application Support Specialist", "fit": 87, "ats": 90, "url": "https://nz.seek.com/job/96343563", "status": "Skipped"})
            tr.add_row(ws, "Shortlist", {"company": "Acme", "role": "Data Analyst", "fit": 87, "ats": 90, "url": "https://nz.seek.com/job/1", "status": "Shortlisted"})
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            filtered_companies = [r[1] for r in wb["Filtered"].iter_rows(min_row=2, values_only=True) if any(r)]
            not_fit_companies = [r[1] for r in wb["Not Fit"].iter_rows(min_row=2, values_only=True) if any(r)]
            ready_companies = [r[1] for r in wb["Ready (Not Submitted)"].iter_rows(min_row=2, values_only=True) if any(r)]
            self.assertNotIn("Powerco", filtered_companies)
            self.assertIn("Powerco", not_fit_companies)
            self.assertNotIn("Powerco", ready_companies)
            self.assertIn("Acme", filtered_companies)

    def test_expired_unapplied_role_leaves_filtered(self):
        # A role whose closing date has passed while Rahul has not applied is
        # no longer actionable: it leaves Filtered and stays only in the master
        # sheet. Applied roles are exempt, and an unknown closing date never
        # hides a role (13 Dec 2026).
        self.assertTrue(tr.closing_passed("2020-01-01"))
        self.assertFalse(tr.closing_passed("2999-01-01"))
        self.assertFalse(tr.closing_passed(""))
        self.assertFalse(tr.closing_passed(None))
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "ExpiredCo", "role": "Data Analyst", "fit": 90, "ats": 95, "url": "https://nz.seek.com/job/1", "status": "Shortlisted", "date_closing": "2020-01-01"})
            tr.add_row(ws, "Shortlist", {"company": "OpenCo", "role": "Data Analyst", "fit": 90, "ats": 95, "url": "https://nz.seek.com/job/2", "status": "Shortlisted", "date_closing": "2999-01-01"})
            tr.add_row(ws, "Shortlist", {"company": "AppliedCo", "role": "Data Analyst", "fit": 90, "ats": 95, "url": "https://nz.seek.com/job/3", "status": "Applied", "date_closing": "2020-01-01"})
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            filtered_companies = [r[1] for r in wb["Filtered"].iter_rows(min_row=2, values_only=True) if any(r)]
            submitted_companies = [r[1] for r in wb["Submitted"].iter_rows(min_row=2, values_only=True) if any(r)]
            master_companies = [r[1] for r in wb["Applications"].iter_rows(min_row=2, values_only=True) if any(r)]
            expired_companies = [r[1] for r in wb["Expired"].iter_rows(min_row=2, values_only=True) if any(r)]
            self.assertNotIn("ExpiredCo", filtered_companies)
            self.assertIn("ExpiredCo", master_companies)   # never deleted, just moved off Filtered
            self.assertIn("ExpiredCo", expired_companies)  # visible on the Expired tab
            self.assertIn("OpenCo", filtered_companies)
            self.assertNotIn("OpenCo", expired_companies)
            self.assertIn("AppliedCo", submitted_companies)  # applied roles are exempt
            self.assertIn("AppliedCo", filtered_companies)
            self.assertNotIn("AppliedCo", expired_companies)

    def test_priority_score_blends_match_and_freshness(self):
        # Freshness carries the highest weight (60%) with Match secondary (40%).
        self.assertEqual(tr.priority_score(90, 100), 96.0)
        self.assertEqual(tr.priority_score(80, 100), 92.0)
        self.assertEqual(tr.priority_score(100, 0), 40.0)
        self.assertEqual(tr.priority_score(90, ""), 90.0)
        self.assertEqual(tr.priority_score("", 100), "")
        self.assertEqual(tr.priority_score(None, 100), "")

    def test_experience_fit_and_salary_band_flags(self):
        # Experience Fit: 3.5 relevant years (+1.5 local = 5 only with no JD cap)
        self.assertEqual(tr._experience_fit("Data Analyst with 3+ years experience"), "Meets (3.5y)")
        self.assertEqual(tr._experience_fit("Requires 5 years of data analysis experience"), "Needs full 5y")
        self.assertEqual(tr._experience_fit("2-4 years of experience preferred"), "Cap-risk (<5y)")
        self.assertEqual(tr._experience_fit("Minimum 8 years in a similar role"), "Short (6+y)")
        self.assertEqual(tr._experience_fit("Great team culture and training provided"), "Not stated")
        # Salary Band vs $80k-$100k profile target
        self.assertEqual(tr._salary_band("Salary $130,000 per annum"), "Above target")
        self.assertEqual(tr._salary_band("Salary range: $75,000 - $80,000 per year"), "At floor")
        self.assertEqual(tr._salary_band("Remuneration $85,000 - $95,000"), "Within target")
        self.assertEqual(tr._salary_band("Pay $60,000 - $70,000 per annum"), "Below floor")
        self.assertEqual(tr._salary_band("$110 per hour contract"), "Above target")
        self.assertEqual(tr._salary_band("No salary disclosed for this role"), "Not stated")

    def test_priority_column_and_filtered_order_prefers_fresher(self):
        from datetime import date as _d, timedelta as _td
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "StaleCo", "role": "Data Analyst", "fit": 95, "ats": 90, "url": "x/stale", "status": "Shortlisted", "date_posted": (_d.today() - _td(days=14)).isoformat()})
            tr.add_row(ws, "Shortlist", {"company": "FreshCo", "role": "Data Analyst", "fit": 90, "ats": 90, "url": "x/fresh", "status": "Shortlisted", "date_posted": _d.today().isoformat()})
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            headers = [c.value for c in wb["Applications"][1]]
            self.assertIn("Priority Score", headers)
            pcol = headers.index("Priority Score") + 1
            vals = {r[1]: r[pcol - 1] for r in wb["Applications"].iter_rows(min_row=2, values_only=True) if any(r)}
            self.assertEqual(vals.get("FreshCo"), 96.0)
            self.assertEqual(vals.get("StaleCo"), 53.0)
            filtered = [r for r in wb["Filtered"].iter_rows(min_row=2, values_only=True) if any(r)]
            self.assertEqual([r[1] for r in filtered], ["FreshCo", "StaleCo"])

    def test_freshness_score_formula(self):
        from datetime import date as _d
        today = _d(2026, 12, 10)
        self.assertEqual(tr.freshness_score("2026-12-10", today), 100.0)
        self.assertEqual(tr.freshness_score("2026-12-09", today), 90.6)
        self.assertEqual(tr.freshness_score("2026-12-03", today), 50.0)
        self.assertEqual(tr.freshness_score("2026-11-26", today), 25.0)
        self.assertEqual(tr.freshness_score("2026-12-12", today), 100.0)  # future clamps
        self.assertEqual(tr.freshness_score("", today), "")
        self.assertEqual(tr.freshness_score(None, today), "")
        self.assertEqual(tr._posted_ago_days("Posted 3h ago"), 0.125)
        self.assertEqual(tr._posted_ago_days("Posted 2d ago"), 2.0)
        self.assertEqual(tr._posted_ago_days("Posted 1w ago"), 7.0)
        self.assertAlmostEqual(tr._posted_ago_days("Posted 34m ago"), 34 / 1440)
        self.assertEqual(tr._posted_ago_days("Posted just now"), 0.0)
        self.assertIsNone(tr._posted_ago_days("no stamp here"))

    def test_sheets_autofit_centered_after_rebuild(self):
        # User rule: every tracker sheet keeps autofit column widths and
        # centre-aligned cells after a rebuild.
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company": "FormatCo", "role": "Senior Data Analyst",
                                         "fit": 80, "ats": 80, "url": "x/fmt", "status": "Shortlisted"})
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            for name in wb.sheetnames:
                sheet = wb[name]
                for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 5),
                                           max_col=min(sheet.max_column, 17)):
                    for cell in row:
                        self.assertEqual(cell.alignment.horizontal, "center", f"{name}!{cell.coordinate}")
                        self.assertEqual(cell.alignment.vertical, "center", f"{name}!{cell.coordinate}")
                self.assertIsNotNone(sheet.column_dimensions["B"].width, f"{name} column B width")
                self.assertGreaterEqual(sheet.column_dimensions["B"].width, tr.COL_WIDTH_MIN)

    def test_freshness_column_populated_in_rebuild(self):
        from datetime import date as _d
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); tr.init_workbook(ws, force=True)
            jd_dir = ws / "jds"; jd_dir.mkdir(exist_ok=True)
            (jd_dir / "fresh.json").write_text(json.dumps({"url": "https://nz.seek.com/job/111", "text": "Posted 7d ago Data Analyst"}))
            tr.add_row(ws, "Shortlist", {"company": "AgoCo", "role": "Data Analyst", "url": "https://nz.seek.com/job/111", "status": "Shortlisted"})
            tr.add_row(ws, "Shortlist", {"company": "TodayCo", "role": "Data Analyst", "url": "https://nz.seek.com/job/222", "status": "Shortlisted", "date_posted": _d.today().isoformat()})
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            headers = [c.value for c in wb["Applications"][1]]
            self.assertIn("Freshness Score", headers)
            fcol = headers.index("Freshness Score") + 1
            vals = {}
            for r in wb["Applications"].iter_rows(min_row=2, values_only=True):
                if any(r): vals[r[1]] = r[fcol - 1]
            self.assertEqual(vals.get("AgoCo"), 50.0)
            self.assertEqual(vals.get("TodayCo"), 100.0)
            sheaders = [c.value for c in wb["Filtered"][1]]
            self.assertIn("Freshness Score", sheaders)

    def test_canonical_tracker_mirrors_to_local_copy(self):
        # User rule: repo + local (E-drive) tracker copies always stay in sync.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); ws_a = root / "repo" / "nz-job-hunt"; ws_b = root / "local" / "nz-job-hunt"
            ws_a.mkdir(parents=True); ws_b.mkdir(parents=True)
            original = tr.CANONICAL_TRACKER_PATHS
            tr.CANONICAL_TRACKER_PATHS = [ws_a / "applications.xlsx", ws_b / "applications.xlsx"]
            try:
                tr.init_workbook(ws_a, force=True)
                (ws_a / "scores.json").write_text(json.dumps([{"jd": "x/1", "fit_score": 78.8}]))
                tr.add_row(ws_a, "Shortlist", {"company": "Basketball New Zealand", "role": "Data & Insights Analyst", "fit": 78.8, "ats": 83.3, "url": "https://nz.seek.com/job/96365755", "status": "Applied"})
                mirrored = ws_b / "applications.xlsx"
                self.assertTrue(mirrored.exists(), "canonical A must mirror to local B")
                self.assertTrue((ws_b / "scores.json").exists(), "sibling scores.json must mirror too")
                wb = __import__("openpyxl").load_workbook(mirrored)
                submitted = [r for r in wb["Submitted"].iter_rows(min_row=2, values_only=True) if any(r)]
                self.assertEqual(len(submitted), 1)
                self.assertEqual(submitted[0][10], "Applied")
                # Non-canonical workspaces must NOT mirror (tests cannot clobber B).
                before = mirrored.read_bytes()
                ws_c = root / "tmpws"; ws_c.mkdir()
                tr.init_workbook(ws_c, force=True)
                tr.add_row(ws_c, "Shortlist", {"company": "Other", "role": "Temp", "url": "x/9", "status": "Shortlisted"})
                self.assertEqual(mirrored.read_bytes(), before)
            finally:
                tr.CANONICAL_TRACKER_PATHS = original

    def test_import_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); tr.init_workbook(ws, force=True)
            scores = [
                {"title": "Data Analyst", "company": "Acme", "fit_score": 85, "ats_score": 80, "jd": "x/1", "summary": "s", "matched_skills": ["SQL"], "missing_skills": []},
                {"title": "Other", "company": "X", "fit_score": 45, "jd": "x/2"},
            ]
            sp = ws / "scores.json"; sp.write_text(json.dumps(scores))
            tr.import_scores(ws, sp, min_score=0)
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            self.assertGreaterEqual(wb["Applications"].max_row, 3)
            self.assertIn("Filtered", wb.sheetnames)

    def test_import_scores_honours_min_fit(self):
        # The workflow passes --min 60, so low-fit ads must not be added.
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); tr.init_workbook(ws, force=True)
            scores = [
                {"title": "Strong Role", "company": "Acme", "fit_score": 85, "ats_score": 80, "jd": "x/1"},
                {"title": "Weak Role", "company": "X", "fit_score": 45, "ats_score": 50, "jd": "x/2"},
                {"title": "No Score Role", "company": "Y", "jd": "x/3"},
            ]
            sp = ws / "scores.json"; sp.write_text(json.dumps(scores))
            tr.import_scores(ws, sp, min_score=60)
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            titles = [r[2] for r in wb["Applications"].iter_rows(min_row=2, values_only=True) if any(r)]
            self.assertIn("Strong Role", titles)
            self.assertNotIn("Weak Role", titles)
            self.assertNotIn("No Score Role", titles)


class TestDiscovery(unittest.TestCase):
    def test_canonical(self):
        self.assertEqual(d.canonical_key("https://www.seek.co.nz/job/123?x=1"), "123")
        self.assertEqual(d.canonical_key("https://nz.seek.com/job/123"), "123")
        self.assertEqual(d.canonical_key("https://nz.seek.com/job/123/"), "123")

    def test_dedupe(self):
        df = pd.DataFrame([
            {"Application Link": "https://www.seek.co.nz/job/1", "Job Title": "Data Analyst", "Company": "Acme", "Source": "seek"},
            {"Application Link": "https://nz.seek.com/job/1", "Job Title": "Data Analyst", "Company": "Acme", "Source": "linkedin"},
            {"Application Link": "x", "Job Title": "Other", "Company": "Beta", "Source": "seek"},
        ])
        out = d.dedupe_jobs(df); self.assertEqual(len(out), 2)

    def test_source_registry_seek_is_honest_blocked(self):
        reg = d.source_registry()
        # SEEK's search API returns HTTP 403 (verified Dec 2026 sync runs):
        # the registry must say blocked, not active, and say why.
        self.assertEqual(reg["seek"]["status"], "blocked")
        self.assertIn("403", reg["seek"]["notes"])
        # Govt adapter verified returning rows (Dec 2026).
        self.assertEqual(reg["govt"]["status"], "active")
        self.assertIn("Verified", reg["govt"]["notes"])
        # No source may claim "active" without evidence notes.
        for key, entry in reg.items():
            if entry["status"] == "active":
                self.assertTrue(entry.get("notes"), key)

    def test_company_matching_no_substring_false_positives(self):
        # The reported #18 false positives: an "EY" watch-list entry must not
        # sweep up unrelated employers whose names merely contain the letters.
        self.assertTrue(d.company_matches("EY", "EY"))
        self.assertTrue(d.company_matches("EY", "EY New Zealand"))
        self.assertTrue(d.company_matches("EY", "EY NZ"))
        self.assertTrue(d.company_matches("EY", "Ernst & Young"))
        self.assertFalse(d.company_matches("EY", "Worley"))
        self.assertFalse(d.company_matches("EY", "Beyond Recruitment"))
        self.assertFalse(d.company_matches("EY", "Sydney Water"))
        self.assertFalse(d.company_matches("EY", "MoneyHub"))
        # Name variants for known NZ employers match each other.
        self.assertTrue(d.company_matches("One NZ", "One New Zealand"))
        self.assertTrue(d.company_matches("One New Zealand", "One NZ"))
        self.assertTrue(d.company_matches("ANZ", "ANZ Bank New Zealand Limited"))
        # Legal suffixes and casing do not matter; extra tokens do.
        self.assertTrue(d.company_matches("Acme", "ACME Ltd"))
        self.assertFalse(d.company_matches("Acme", "Acme Widgets"))
        self.assertFalse(d.company_matches("", "Acme"))
        self.assertFalse(d.company_matches("Acme", ""))

    def test_check_watchlist_counts_only_exact_employers(self):
        df = pd.DataFrame([
            {"Company": "EY New Zealand", "Job Title": "Analyst"},
            {"Company": "EY", "Job Title": "Consultant"},
            {"Company": "Worley", "Job Title": "Engineer"},
            {"Company": "Beyond Recruitment", "Job Title": "Consultant"},
            {"Company": "One New Zealand", "Job Title": "Analyst"},
        ])
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            d.add_watchlist_company(ws, "EY")
            d.add_watchlist_company(ws, "One NZ")
            # Alias dedupe: adding the variant again must not duplicate.
            companies = d.add_watchlist_company(ws, "One New Zealand")
            self.assertEqual(len(companies), 2)
            checks = {c["company"]: c for c in d.check_watchlist(ws, df)}
            self.assertEqual(checks["EY"]["count"], 2)
            self.assertEqual(checks["One NZ"]["count"], 1)

    def test_recruiter(self):
        info = d.extract_recruiter_info("Recruiter: Jane Smith\nContact: jane@hays.net.nz", company="Hays")
        self.assertIn("Jane Smith", info["recruiter_name"]); self.assertEqual(info["contact_email"], "jane@hays.net.nz"); self.assertTrue(info["recruiter_posted"])

    def test_apply_link_paste(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); tr.init_workbook(ws, force=True)
            # Hermetic: use the synthetic PROFILE above written into the
            # temp workspace, never the personal profile.json (absent on a
            # fresh clone by design -- see issue #1).
            fake_profile = ws / "profile.json"
            fake_profile.write_text(json.dumps(PROFILE))
            result = d.apply_link(
                ws, jd_text="Senior Data Analyst. Required SQL Python. $90k. NZ citizen. Auckland hybrid.",
                title="Senior Data Analyst", company="TestCo", profile_path=fake_profile,
            )
            self.assertTrue(result["ok"], result)
            wb = __import__("openpyxl").load_workbook(ws / "applications.xlsx")
            self.assertGreaterEqual(wb["Applications"].max_row, 2)

    def test_saved_search_watchlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); ws.mkdir(exist_ok=True)
            d.add_saved_search(ws, "x", keywords=["SQL"], min_match=60, min_ats=70)
            self.assertEqual(len(d.load_saved_searches(ws)), 1)
            d.add_watchlist_company(ws, "Acme")
            self.assertIn("Acme", d.load_watchlist(ws))

    def test_source_registry_honest(self):
        reg = d.source_registry()
        # SEEK search API returns HTTP 403 (verified Dec 2026): honest status
        # is blocked, with the browser fallback + apply-link paths named.
        self.assertEqual(reg["seek"]["status"], "blocked")
        self.assertIn("403", reg["seek"]["notes"])
        self.assertEqual(reg["indeed"]["status"], "blocked")
        self.assertEqual(reg["wowjobs"]["status"], "stub")
