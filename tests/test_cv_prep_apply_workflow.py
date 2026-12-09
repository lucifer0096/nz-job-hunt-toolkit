"""CV prep + apply workflow tests."""
import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts"))

import cv_prep as cv  # noqa
import apply_workflow as w  # noqa
import pandas as pd  # noqa

PROFILE = {"skills": ["SQL","Python","Excel","Power BI","Reporting","Statistics"], "seniority":"senior", "target_titles":["Data Analyst"], "years_experience":5}


class TestCVPrep(unittest.TestCase):
    def test_recommended_cv(self):
        self.assertIn("Data-Analyst", cv.recommended_cv("Data Analyst", "SQL, Python"))
        self.assertIn("Application-Specialist", cv.recommended_cv("Application Specialist", "SAP"))
        self.assertIn("Business-Analyst", cv.recommended_cv("Business Analyst", ""))

    def test_tailor_no_fabrication(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "cv.md"; p.write_text("# Name\n## Summary\nReal summary.\n## Skills\nSQL, Python\n## Experience\n- Built reports\n")
            out = cv.tailor_cv_markdown(p, "Data Analyst", "SQL Python required", company="X", match_skills=["SQL"], missing_skills=["Snowflake"])
            self.assertIn("no fabricated experience", out["markdown"].lower())
            self.assertIn("Snowflake", out["markdown"])
            self.assertIn("Do **not** add them", out["markdown"])

    def test_docx_pdf_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "cv.md"; p.write_text("# Name\n## Summary\nReal\n## Skills\nSQL\n")
            md_path = Path(tmp) / "out.md"; md_path.write_text("# T\n## S\n- a\n")
            docx_path = Path(tmp) / "out.docx"; cv.write_docx_from_markdown("# T\n## S\n- a\n", docx_path)
            self.assertTrue(docx_path.exists() and docx_path.stat().st_size > 0)

    def test_cover_letter(self):
        letter = cv.generate_cover_letter("Data Analyst", "Acme", match_skills=["SQL"], missing_skills=["Snowflake"], evidence_lines=[{"skill":"SQL","snippet":"SQL evidence","matched":True}], tone="professional", length="short", workspace=None, save_version=False)
        self.assertIn("Data Analyst", letter["letter_md"]); self.assertIn("Snowflake", letter["letter_md"]); self.assertIn("not claim", letter["letter_md"].lower())
        self.assertIn("Cannot claim", letter["letter_md"])

    def test_ats_keyword(self):
        ats = cv.ats_keyword_optimiser("SQL Python reporting", "SQL Python Snowflake required. Preferred Tableau.", profile={"skills":[]}, match_skills=["SQL","Python","Snowflake","Tableau"], missing_skills=[])
        self.assertTrue(any(k["keyword"] == "SQL" and k["in_cv"] for k in ats["coverage"]))
        self.assertIn("Snowflake", ats["missing_required_keywords"]); self.assertIn("honest_caveat", ats)

    def test_interview_prep(self):
        ip = cv.interview_prep("Data Analyst", "Acme", jd_text="About us: Acme.", match_skills=["SQL"], missing_skills=["X"])
        self.assertTrue(ip["likely_questions"]); self.assertTrue(ip["star_stories"]); self.assertIn("honest_gaps", ip)

    def test_recruiter_outreach(self):
        out = cv.recruiter_outreach("Data Analyst", "Acme", recruiter_name="Jane", match_skills=["SQL"], stage="follow_up")
        self.assertIn("Following up", out["email_draft"]["subject"]); self.assertTrue(out["follow_up_schedule"]); self.assertIn("honest_note", out)

    def test_profile_suggestions_require_approval(self):
        sugg = cv.suggested_profile_updates(PROFILE)
        self.assertIn("suggested_skills_to_add", sugg)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "profile.json"; p.write_text(json.dumps(PROFILE))
            r1 = cv.apply_profile_update(p, suggested_skills=["Git"], approved=False); self.assertFalse(r1["applied"])
            r2 = cv.apply_profile_update(p, suggested_skills=["Git"], approved=True); self.assertTrue(r2["applied"]); self.assertIn("Git", r2["added_skills"])


class TestApplyWorkflow(unittest.TestCase):
    def test_kanban_move_notes_attachments(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); 
            import tracker as tr
            tr.init_workbook(ws, force=True)
            tr.add_row(ws, "Shortlist", {"company":"Acme","role":"Data Analyst","url":"x/1","fit":85,"ats":80,"status":"Shortlisted"})
            kb = w.kanban_board(pd.DataFrame([{"Status":"Shortlisted"}]))
            self.assertIn("Shortlisted", kb["counts"])
            self.assertTrue(w.move_card(ws, "x/1", "Applied", notes_append="applied"))
            self.assertTrue(w.add_note(ws, "x/1", "hello", tag="test"))
            att = w.add_attachment(ws, "x/1", b"data", "note.txt", kind="other")
            self.assertTrue(att.exists()); self.assertEqual(w.read_attachment(ws, "x/1", att.name), b"data")

    def test_reminders_interviews(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); ws.mkdir(exist_ok=True)
            w.add_reminder(ws, "x/1", "follow-up", (date.today() + timedelta(days=3)).isoformat(), note="x")
            self.assertTrue(w.check_reminders(ws, days_ahead=14))
            iv = w.add_interview(ws, "x/1", role_title="X", interviewer="J", interview_date=date.today().isoformat(), stage="technical", outcome="pending")
            self.assertTrue(w.list_interviews(ws, "x/1")); self.assertTrue(w.update_interview(ws, iv["id"], outcome="rejected"))
            ics = w.reminders_to_ics(w.check_reminders(ws, days_ahead=30)); self.assertIn("BEGIN:VCALENDAR", ics)

    def test_conversion_funnel(self):
        df = pd.DataFrame([
            {"Match Score":85,"ATS Score":80,"Status":"Shortlisted","Source":"seek","Job Title":"X","Company":"A","Date Posted":"2026-12-01","Date":"2026-12-03"},
            {"Match Score":90,"ATS Score":88,"Status":"Submitted","Source":"seek","Job Title":"Y","Company":"B","Date Posted":"2026-12-01","Date":"2026-12-03"},
            {"Match Score":92,"ATS Score":90,"Status":"Interview","Source":"linkedin","Job Title":"Z","Company":"C"},
            {"Match Score":40,"ATS Score":50,"Status":"Skipped","Source":"govt"},
        ])
        f = w.conversion_funnel(df); 
        self.assertTrue(f["available"]); self.assertEqual(f["totals"]["matching"], 3); self.assertIn("response_rate", f); self.assertIn("winning_patterns", f)

    def test_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp); ws.mkdir(exist_ok=True)
            pkg = w.create_application_package(ws, "x/1", role_title="Data Analyst", company="Acme", jd_text="jd", match_score=85, ats_score=80, match_skills=["SQL"], missing_skills=["X"])
            self.assertTrue(pkg["ok"]); self.assertIn("checklist.md", pkg["files"]); self.assertIn("scoring_snapshot.json", pkg["files"]); self.assertIn("job_description.txt", pkg["files"])

    def test_email_classify_link(self):
        self.assertEqual(w.classify_email("Thank you; we would like to invite you to a technical interview", "Re: app")["category"], "interview_invite")
        self.assertEqual(w.classify_email("We are pleased to offer you employment", "Offer")["category"], "offer")
        self.assertEqual(w.classify_email("Unfortunately we will not be proceeding", "x")["category"], "rejection")
        df = pd.DataFrame([{"Job Title":"Senior Data Analyst","Company":"Acme","Job URL":"x/1"}])
        # scan synthetic local inbox fixture
        with tempfile.TemporaryDirectory() as tmp:
            eml = Path(tmp) / "i.eml"; eml.write_text("From: jane@x.com\nSubject: Re: Senior Data Analyst at Acme - interview\n\nWe would like to invite you to interview.")
            results = w.scan_local_inbox(Path(tmp), tmp, df=df)
            self.assertTrue(results); self.assertEqual(results[0]["category"], "interview_invite")
