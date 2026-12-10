"""CV prep + apply workflow tests."""
import json
import os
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
            self.assertIn("Real summary.", out["markdown"])
            self.assertIn("SQL, Python", out["markdown"])
            self.assertIn("- Built reports", out["markdown"])
            self.assertNotIn("Snowflake", out["markdown"])   # no generated honest-check clutter inside CV
            self.assertIn("Snowflake", out["honest_gaps"])   # honest checks returned separately for versioning
            self.assertNotIn("Do **not** add them", out["markdown"])
            self.assertNotIn("Role-relevant matched keywords", out["markdown"])
            self.assertNotIn("Targeted re-positioning", out["markdown"])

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


class TestMasterFormatPreservation(unittest.TestCase):
    def _make_master(self, path: Path) -> list[str]:
        from docx import Document
        doc = Document()
        section = doc.sections[0]
        section.page_width = 7772400
        section.page_height = 10058400
        section.left_margin = 360045
        section.right_margin = 360045
        section.top_margin = 288290
        section.bottom_margin = 360045

        contact = doc.add_paragraph(); contact_run = contact.add_run("CONTACT"); contact_run.bold = True
        summary = doc.add_paragraph(); summary_run = summary.add_run("PROFESSIONAL SUMMARY"); summary_run.bold = True
        original = [
            "CONTACT",
            "PROFESSIONAL SUMMARY",
            "Original professional summary.",
            "Core Skills and Tools",
            "SQL, Excel, Power BI; reconciliation (accuracy, validation)",
            "Tools and Platforms",
            "Microsoft Excel, Microsoft Power BI",
            "Work Experience",
            "Original experience line.",
            "Original projects line.",
            "EDUCATION",
            "Original education line.",
        ]
        summary_body = doc.add_paragraph(original[2]); summary_body.runs[0].italic = True
        core = doc.add_paragraph(original[3]); core.runs[0].bold = True
        skills = doc.add_paragraph(original[4]); skills.style = "List Paragraph"; skills.runs[0].font.name = "Calibri"
        tools_heading = doc.add_paragraph(original[5]); tools_heading.runs[0].font.size = None
        tools_body = doc.add_paragraph(original[6]); tools_body.runs[0].font.name = "Calibri"
        experience = doc.add_paragraph(original[7]); experience.runs[0].bold = True
        doc.add_paragraph(original[8])
        doc.add_paragraph(original[9])
        education = doc.add_paragraph(original[10]); education.runs[0].bold = True
        doc.add_paragraph(original[11])
        doc.save(str(path))
        return original

    def test_master_format_and_original_content_preserved_docx(self):
        import shutil
        import zipfile
        from docx import Document

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            master = tmp_path / "master.docx"
            original_lines = self._make_master(master)
            output = tmp_path / "tailored.docx"
            rendered_path = cv.render_docx_preserving_master_format(
                master,
                output,
                role_title="Data Analyst",
                company="Acme",
                match_skills=["SQL", "Excel"],
                missing_skills=["Snowflake"],
                insert_match_keywords=True,
                insert_repositioning=True,
                append_honest_checks=True,
            )
            self.assertTrue(rendered_path.exists() and rendered_path.stat().st_size > 0)
            rendered_doc = Document(str(rendered_path))
            rendered_lines = [p.text.strip() for p in rendered_doc.paragraphs if p.text.strip()]

            # All original lines are retained; original order remains intact.
            rendered_index = {line: [] for line in original_lines}
            for index, line in enumerate(rendered_lines):
                if line in rendered_index:
                    rendered_index[line].append(index)
            for line in original_lines:
                self.assertTrue(rendered_index[line], f"original line missing: {line[:30]}")
            original_positions = [rendered_index[line][0] for line in original_lines]
            self.assertEqual(original_positions, sorted(original_positions))

            joined = "\n".join(rendered_lines)
            self.assertIn("Targeted re-positioning for Data Analyst at Acme", joined)
            self.assertIn("Role-relevant matched keywords (already supported in original CV): SQL, Excel", joined)
            self.assertIn("Honest gap + do not claim list", joined)
            self.assertIn("Snowflake", joined)
            self.assertIn("No invented experience", joined)
            self.assertTrue(any(line.startswith("- ") for line in rendered_lines))

            # Page setup + styles + numbering + run formatting preserved.
            original_doc = Document(str(master))
            original_section = original_doc.sections[0]; rendered_section = rendered_doc.sections[0]
            for attr in ["page_width", "page_height", "left_margin", "right_margin", "top_margin", "bottom_margin", "orientation"]:
                self.assertEqual(getattr(original_section, attr), getattr(rendered_section, attr), attr)
            self.assertEqual(len(original_doc.styles), len(rendered_doc.styles))
            with zipfile.ZipFile(master) as original_zip, zipfile.ZipFile(rendered_path) as rendered_zip:
                names = original_zip.namelist()
                for package_part in ["word/styles.xml", "word/numbering.xml", "word/theme/theme1.xml", "word/fontTable.xml"]:
                    if package_part in names:
                        self.assertEqual(original_zip.read(package_part), rendered_zip.read(package_part), package_part)
            original_bold = next(p for p in original_doc.paragraphs if p.text == "PROFESSIONAL SUMMARY").runs[0].bold
            rendered_bold = next(p for p in rendered_doc.paragraphs if p.text == "PROFESSIONAL SUMMARY").runs[0].bold
            self.assertEqual(original_bold, rendered_bold)
            original_italic = next(p for p in original_doc.paragraphs if p.text == original_lines[2]).runs[0].italic
            rendered_italic = next(p for p in rendered_doc.paragraphs if p.text == original_lines[2]).runs[0].italic
            self.assertEqual(original_italic, rendered_italic)

    def test_basketball_nz_auto_project_changes(self):
        changes = cv.recommended_project_changes("Data & Insights Analyst", "Basketball New Zealand", "Wellington")
        project_titles = [project[0].split(" | ", 1)[0] for project in changes["extra_projects"]]
        self.assertIn("NBA Analytics", project_titles)
        self.assertIn("Online Retail Sales & Customer Lifetime Value Analysis", project_titles)
        self.assertIn("NZ Jobs Dashboard", changes["remove_projects"])
        self.assertEqual(changes["replacements"].get("Auckland"), "Wellington")
        joined = "\n".join(line for project in changes["extra_projects"] for line in project)
        self.assertNotIn("Stephen Curry", joined)
        self.assertNotIn("Steph Curry", joined)


    def test_clean_default_and_verified_extra_project_and_header(self):
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp); master = tmp_path / "master.docx"; self._make_master(master); output = tmp_path / "clean.docx"
            rendered_path = cv.render_docx_preserving_master_format(
                master, output, match_skills=["SQL"], missing_skills=["X"],
                replacements={"CONTACT": "Wellington, New Zealand"},
                extra_projects=[[
                    "NBA Analytics | Python, Streamlit, Data Analytics, GitHub Actions",
                    "Built NBA + WNBA schedule, standings, player profile, awards + all-history reporting across collected seasons.",
                    "Used verified ESPN data + transparent formulas + leak-free projections + lineup optimisation.",
                ]],
            )
            doc = Document(str(rendered_path)); lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]; joined = "\n".join(lines)
            self.assertNotIn("Role-relevant matched keywords", joined)
            self.assertNotIn("Targeted re-positioning", joined)
            self.assertNotIn("Honest gap + do not claim list", joined)
            self.assertNotIn("No invented experience", joined)
            self.assertIn("Wellington, New Zealand", joined)
            self.assertIn("NBA Analytics | Python, Streamlit, Data Analytics, GitHub Actions", joined)
            self.assertLess(joined.index("NBA Analytics"), joined.index("EDUCATION"))
            self.assertGreater(joined.index("NBA Analytics"), joined.index("Original projects line."))
            non_empty = [p for p in doc.paragraphs if p.text.strip()]
            for header_para in non_empty[:3]:
                self.assertEqual(header_para.alignment, WD_ALIGN_PARAGRAPH.CENTER)

    def test_output_dir_and_repo_heading_aliases(self):
        import shutil
        from docx import Document

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp); workspace = tmp_path / "nz-job-hunt"; master_cvs = workspace / "Master CVs"
            workspace.mkdir(); master_cvs.mkdir()
            master = tmp_path / "master.docx"; self._make_master(master); shutil.copyfile(master, master_cvs / "master.docx")
            # Isolate test output; production defaults to E drive when mounted.
            previous_output_dir = os.environ.get("NZ_JOB_HUNT_OUTPUT_DIR")
            explicit_output_dir = workspace / cv.OUTPUT_DIR_NAME
            os.environ["NZ_JOB_HUNT_OUTPUT_DIR"] = str(explicit_output_dir)
            try:
                result = cv.generate_tailored_cv(
                    workspace,
                    "Data Analyst",
                    "SQL Excel data quality reporting",
                    company="Acme",
                    match_skills=["SQL"],
                    output_formats=["docx"],
                    profile={"skills": ["SQL"]},
                    master_cv_name="master.docx",
                )
            finally:
                if previous_output_dir is None:
                    os.environ.pop("NZ_JOB_HUNT_OUTPUT_DIR", None)
                else:
                    os.environ["NZ_JOB_HUNT_OUTPUT_DIR"] = previous_output_dir
            self.assertTrue(result["ok"], result)
            output = Path(result["outputs"]["docx"])
            self.assertEqual(output.parent, explicit_output_dir)
            self.assertTrue(output.exists())

            # No source repo/master content changed.
            self.assertEqual(master.read_bytes(), (master_cvs / "master.docx").read_bytes())

    def _links_of(self, doc):
        from docx.oxml.ns import qn
        out = []
        for para in doc.paragraphs:
            for hl in para._p.iter(qn("w:hyperlink")):
                text = "".join(t.text or "" for t in hl.iter(qn("w:t")))
                out.append((text, doc.part.rels[hl.get(qn("r:id"))].target_ref))
        return out

    def _make_hyperlink_master(self, path: Path) -> None:
        """Master shaped like the user's real CV: 20pt name, contact para with a
        hand-made email hyperlink (display != mailto target), project templates."""
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.shared import Pt

        doc = Document()
        name = doc.add_paragraph(); run = name.add_run("RAHUL BHASKARAN"); run.bold = True; run.font.size = Pt(20)
        contact = doc.add_paragraph(); contact.add_run("Auckland, New Zealand | +64 290 222 7420 | ")
        hyperlink = OxmlElement("w:hyperlink")
        hyperlink.set(qn("r:id"), doc.part.rels.get_or_add_ext_rel(RT.HYPERLINK, "mailto:rahulbhaskaran96nz@gmail.com"))
        link_run = OxmlElement("w:r"); link_text = OxmlElement("w:t"); link_text.text = "rahulbhaskaran96@gmail.com"
        link_run.append(link_text); hyperlink.append(link_run); contact._p.append(hyperlink)
        doc.add_paragraph("NZ Post-Study Work Visa (open) | Valid to 28 July 2028")
        doc.add_paragraph("PROFESSIONAL SUMMARY")
        doc.add_paragraph("Data Analyst with five years of experience across analytics, reporting and insights delivery.")
        doc.add_paragraph("Core Skills and Tools")
        doc.add_paragraph("SQL, Excel, Power BI, Tableau")
        portfolio = doc.add_paragraph(); portfolio.add_run("Selected Portfolio Projects - ").font.size = Pt(14)
        portfolio_link = OxmlElement("w:hyperlink")
        portfolio_link.set(qn("r:id"), doc.part.rels.get_or_add_ext_rel(RT.HYPERLINK, "https://github.com/lucifer0096/data-portfolio"))
        portfolio_run = OxmlElement("w:r"); portfolio_text = OxmlElement("w:t"); portfolio_text.text = "https://github.com/lucifer0096/data-portfolio"
        portfolio_run.append(portfolio_text); portfolio_link.append(portfolio_run); portfolio._p.append(portfolio_link)
        title = doc.add_paragraph("British Airways Reviews Dashboard | Tableau")
        title.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY; title.runs[0].font.size = Pt(11)
        body = doc.add_paragraph("Built a dynamic Tableau dashboard from 1,300+ customer reviews analysed for reporting.")
        body.style = "List Paragraph"; body.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY; body.runs[0].font.size = Pt(11)
        doc.add_paragraph("EDUCATION")
        doc.add_paragraph("Auckland University of Technology (AUT) - Master of Analytics")
        doc.save(str(path))

    def test_cv_hyperlink_survives_replacement_and_email_target_preserved(self):
        from docx import Document

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp); master = tmp_path / "master.docx"; self._make_hyperlink_master(master)
            output = tmp_path / "out.docx"
            cv.render_docx_preserving_master_format(master, output, replacements={"Auckland": "Wellington"})
            doc = Document(str(output))
            self.assertIn("Wellington, New Zealand", doc.paragraphs[1].text)
            self.assertIn(
                ("rahulbhaskaran96@gmail.com", "mailto:rahulbhaskaran96nz@gmail.com"),
                self._links_of(doc),
            )
            # Portfolio URL in an existing paragraph became/stayed a real hyperlink.
            self.assertIn(
                ("https://github.com/lucifer0096/data-portfolio", "https://github.com/lucifer0096/data-portfolio"),
                self._links_of(doc),
            )

    def test_inserted_project_clones_master_project_templates(self):
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp); master = tmp_path / "master.docx"; self._make_hyperlink_master(master)
            output = tmp_path / "out.docx"
            cv.render_docx_preserving_master_format(
                master, output,
                extra_projects=[cv.NBA_ANALYTICS_PROJECT],
            )
            doc = Document(str(output))
            by_text = {p.text.strip(): p for p in doc.paragraphs if p.text.strip()}
            title = by_text["NBA Analytics | Python, Streamlit, Data Analytics, GitHub Actions"]
            self.assertEqual(title.style.name, "Normal")
            self.assertEqual(title.alignment, WD_ALIGN_PARAGRAPH.JUSTIFY)
            self.assertEqual(title.runs[0].font.size.pt, 11.0)
            for line in cv.NBA_ANALYTICS_PROJECT[1:]:
                body = by_text[line]
                self.assertEqual(body.style.name, "List Paragraph")
                self.assertEqual(body.alignment, WD_ALIGN_PARAGRAPH.JUSTIFY)
                self.assertEqual(body.runs[0].font.size.pt, 11.0)
            joined = "\n".join(p.text for p in doc.paragraphs)
            self.assertNotIn("Curry", joined)

    def test_letter_contact_hyperlinks_have_correct_targets(self):
        from docx import Document
        from docx.oxml.ns import qn

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            reference = tmp_path / "reference.docx"
            doc = Document()
            doc.add_paragraph("Rahul Bhaskaran", style="Heading 1")
            contact = doc.add_paragraph("Auckland, New Zealand | +64 290 222 7420 | rahulbhaskaran96@gmail.com | linkedin.com/in/rahulbhaskaran096 | github.com/lucifer0096/data-portfolio")
            for _ in range(11):
                doc.add_paragraph("Reference body line.")
            doc.save(str(reference))
            output = tmp_path / "letter.docx"
            cv.render_reference_cover_letter_docx(
                reference, output,
                name="Rahul Bhaskaran",
                contact_line="Wellington, New Zealand | +64 290 222 7420 | rahulbhaskaran96@gmail.com | linkedin.com/in/rahulbhaskaran096 | github.com/lucifer0096/data-portfolio",
                date_text="10 December 2026",
                recipient_company="Basketball New Zealand",
                recipient_location="Wellington Central, Wellington",
                re_subject="Re: Data & Insights Analyst",
                body_paragraphs=["One.", "Two.", "Three."],
            )
            rendered = Document(str(output))
            self.assertEqual(len(rendered.paragraphs), 13)
            links = dict(self._links_of(rendered))
            self.assertEqual(links["rahulbhaskaran96@gmail.com"], "mailto:rahulbhaskaran96@gmail.com")
            self.assertEqual(links["linkedin.com/in/rahulbhaskaran096"], "https://linkedin.com/in/rahulbhaskaran096")
            self.assertEqual(links["github.com/lucifer0096/data-portfolio"], "https://github.com/lucifer0096/data-portfolio")
            # Hyperlink runs carry the Hyperlink character style.
            for hl in rendered.paragraphs[1]._p.iter(qn("w:hyperlink")):
                styles = [c.get(qn("w:val")) for r in hl.iter(qn("w:r")) for c in (r.find(qn("w:rPr")) or []) if c.tag.endswith("}rStyle")]
                self.assertIn("Hyperlink", styles)

    def test_filename_convention_rahul_role_company(self):
        import shutil

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp); workspace = tmp_path / "nz-job-hunt"; master_cvs = workspace / "Master CVs"
            workspace.mkdir(); master_cvs.mkdir()
            master = tmp_path / "master.docx"; self._make_master(master); shutil.copyfile(master, master_cvs / "master.docx")
            previous_output_dir = os.environ.get("NZ_JOB_HUNT_OUTPUT_DIR")
            os.environ["NZ_JOB_HUNT_OUTPUT_DIR"] = str(workspace / cv.OUTPUT_DIR_NAME)
            try:
                result = cv.generate_tailored_cv(
                    workspace, "Data & Insights Analyst", "SQL reporting Wellington",
                    company="Basketball New Zealand", match_skills=["SQL"],
                    output_formats=["docx"],
                    profile={"name": "Rahul Bhaskaran", "skills": ["SQL"]},
                    master_cv_name="master.docx",
                )
                self.assertTrue(result["ok"], result)
                self.assertEqual(Path(result["outputs"]["docx"]).name, "Rahul-Bhaskaran-Data-Insights-Analyst-Basketball-New-Zealand.docx")
                letter = cv.generate_cover_letter(
                    "Data & Insights Analyst", "Basketball New Zealand", "Wellington SQL reporting",
                    match_skills=["SQL"], workspace=workspace,
                    sender_name="Rahul Bhaskaran", sender_location="Wellington, New Zealand",
                )
                self.assertEqual(
                    Path(letter["outputs"]["docx"]).name,
                    "Rahul-Bhaskaran-Data-Insights-Analyst-Basketball-New-Zealand-cover-letter.docx",
                )
            finally:
                if previous_output_dir is None:
                    os.environ.pop("NZ_JOB_HUNT_OUTPUT_DIR", None)
                else:
                    os.environ["NZ_JOB_HUNT_OUTPUT_DIR"] = previous_output_dir
