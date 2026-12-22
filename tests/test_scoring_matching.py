"""Section 2 + scoring unit tests (fixtures separate from personal data)."""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts"))

from score import score_job, WEIGHTS  # noqa
import matching as m  # noqa


PROFILE = {
    "skills": ["SQL", "Python", "Excel", "Power BI", "Tableau", "Git", "Statistics", "Reporting", "Data Analysis", "Business Analysis"],
    "summary": "Senior data analyst",
    "seniority": "senior",
    "years_experience": 5,
    "target_titles": ["Data Analyst", "Business Analyst", "Application Specialist"],
    "salary_min": 80000, "salary_max": 100000, "location": "Auckland, New Zealand",
    "work_rights": "citizen",
    "experience": [], "projects": [],
}

JD = """Senior Data Analyst

Required SQL Python Tableau Power BI Excel Statistics reporting.
Preferred Git. Nice to have machine learning. 
5+ years. NZ citizen. $90,000-$110,000. Auckland hybrid.
Data quality, dashboards, stakeholder reporting."""


class TestScoring(unittest.TestCase):
    def test_score_returns_keys(self):
        result = score_job(PROFILE, {"title": "Senior Data Analyst", "company": "X", "text": JD, "url": "u"})
        for k in ["fit_score", "band", "components", "matched_skills", "missing_skills", "required_missing", "eligibility", "salary", "seniority", "flags", "summary",
                  "sections", "evidence", "eligibility_details", "seniority_detail", "salary_detail", "total_rewards", "title_synonyms", "title_family", "semantic", "rubric"]:
            self.assertIn(k, result, k)
        for c in WEIGHTS:
            self.assertIn(c, result["components"], c)
        self.assertTrue(0 <= result["fit_score"] <= 100)

    def test_weights_sum_100(self):
        self.assertEqual(sum(WEIGHTS.values()), 100)

    def test_seniority_above_profile_penalised_harder_than_below(self):
        # Asymmetric seniority curve (22 Dec 2026): an ad senior to the
        # profile loses more Match points than an ad junior to it.
        prof = dict(PROFILE, seniority="intermediate")
        senior = score_job(prof, {"title": "Senior Data Analyst", "text": JD, "url": "u1"})
        junior = score_job(prof, {"title": "Junior Data Analyst", "text": JD, "url": "u2"})
        self.assertGreater(junior["fit_score"], senior["fit_score"])
        self.assertLess(senior["components"]["seniority"], junior["components"]["seniority"])
        self.assertLessEqual(senior["components"]["seniority"], 7.0)
        self.assertTrue(any("seniority mismatch" in f for f in senior["flags"]))

    def test_missing_skills_detection(self):
        result = score_job(PROFILE, {"title": "X", "text": "data Snowflake Databricks Azure ETL machine learning required", "url": "u"})
        self.assertTrue(any("Snowflake" in s or "snowflake" in s.lower() for s in result["missing_skills"] + result["required_missing"]))


class TestMatching(unittest.TestCase):
    def test_split_sections(self):
        s = m.split_jd_sections(JD)
        self.assertIn("SQL", s["required"])
        self.assertIn("Preferred", s["preferred"])
        self.assertIn("Nice to have", s["nice_to_have"])

    def test_per_section(self):
        ps = m.per_section_skills(PROFILE, JD)
        self.assertIn("SQL", ps["required"]["matched"])
        self.assertIn("machine learning", ps["nice_to_have"]["missing"] + ps["nice_to_have_missing"] + ps["nice_to_have"]["missing"])

    def test_evidence(self):
        ev = m.evidence_for_skill("SQL", PROFILE)
        self.assertTrue(ev["matched"])
        self.assertEqual(ev["source"], "profile.json")

    def test_eligibility(self):
        e = m.eligibility_details(PROFILE, "NZ citizen required. Security clearance. No sponsorship.")
        self.assertTrue(e["nz_citizen_required"])
        self.assertTrue(e["security_clearance_required"])
        self.assertIn("Security clearance required", e["explicit_gaps"])

    def test_salary(self):
        s = m.salary_range("Salary $80,000-$100,000")
        self.assertEqual(s["jd_low"], 80000); self.assertEqual(s["jd_high"], 100000)
        r = m.extract_total_rewards("KiwiSaver match, professional development, flexible hours")
        self.assertTrue(r["has_extra_rewards"])

    def test_title(self):
        syns = m.title_synonyms("Senior Business Analyst")
        self.assertIn("business analyst", syns[0])
        self.assertEqual(m.title_family("Senior Data Analyst"), "data analytics")
        self.assertEqual(m.normalize_title("Senior Data Analyst"), "data analyst")

    def test_recommendations_safe_empty(self):
        r = m.recommendations(None)
        self.assertEqual(r["recurring_titles"], [])

    def test_calibration_honest(self):
        import pandas as pd
        c = m.calibration_report(pd.DataFrame([{"Status": "Shortlisted", "Match Score": 80}]))
        self.assertFalse(c["available"])

    def test_scoring_rubric(self):
        r = m.scoring_rubric()
        self.assertEqual(r["version"], m.RUBRIC_VERSION)
        self.assertEqual(sum(r["weights"].values()), 100)


class TestMatchingAccuracyImprovements(unittest.TestCase):
    def test_ideally_preferred_not_location_preferred(self):
        text = """Wellington based (preferred)
Could this be you?
We're looking for someone who is reliable.
Skills and Experience
Ideally, you will have:
Experience using Excel or Google Sheets.
Basic SQL skills.
"""
        sections = m.split_jd_sections(text)
        self.assertNotIn("Excel", sections["required"])
        self.assertIn("Excel", sections["preferred"])
        self.assertIn("Google Sheets", sections["preferred"])
        self.assertTrue(sections["preferred"].lstrip().startswith("Ideally"))

    def test_verified_or_alternative_not_double_counted(self):
        demanded, matched = __import__("common").apply_or_alternatives(
            ["Excel", "Google Sheets", "SQL"],
            "Microsoft Excel SQL",
            "Experience using Excel or Google Sheets. Basic SQL.",
            ["Excel", "SQL"],
        )
        self.assertEqual(demanded.count("Excel") + demanded.count("Google Sheets"), 1)
        self.assertIn("SQL", demanded)
        self.assertNotIn("Google Sheets", matched)
        self.assertIn("Excel", matched)

    def test_jd_scan_aliases_and_rendered_noise(self):
        profile = {"skills": [], "ats": {}}
        jd = """Could this be you?
We're looking for someone who is organised and reliable.
Ideally, you will have:
Experience using Excel or Google Sheets.
Strong written and verbal communication.
Enjoys solving problems.
Unlock job insights
Report this job advert
"""
        terms = __import__("common").jd_skill_terms(profile, jd)
        self.assertIn("google sheets", [t.lower() for t in terms])
        self.assertIn("organised", [t.lower() for t in terms])
        self.assertIn("problem solving", [t.lower() for t in terms])
        self.assertIn("written communication", [t.lower() for t in terms])
        self.assertNotIn("report", [t.lower() for t in terms])
        self.assertTrue(__import__("common").term_in("problem solving", "problem-solving"))

    def test_score_out_merges_existing_scores_never_shrinks(self):
        # Regression (2026-12-10 CI incident): a run scoring only a subset of
        # JD files must merge into scores.json, never overwrite it wholesale.
        import contextlib, io, json, tempfile
        from pathlib import Path as _P
        score_mod = __import__("score")
        with tempfile.TemporaryDirectory() as tmp:
            root = _P(tmp)
            (root / "profile.json").write_text(json.dumps(PROFILE))
            jd_dir = root / "jds"; jd_dir.mkdir()
            (jd_dir / "a.json").write_text(json.dumps({
                "url": "https://x/1", "title": "Data Analyst", "company": "Acme",
                "text": "SQL Excel reporting dashboards Power BI Tableau. Auckland hybrid."}))
            out = root / "scores.json"
            out.write_text(json.dumps([
                {"jd": "https://x/1", "fit_score": 1.0, "title": "Data Analyst", "ats_score": 88.0},
                {"jd": "https://x/old", "fit_score": 77.0, "title": "Old Role"},
            ]))
            with contextlib.redirect_stdout(io.StringIO()):
                rc = score_mod.main(["--profile", str(root / "profile.json"), "--jd", str(jd_dir),
                                     "--out", str(out), "--min", "0"])
            self.assertEqual(rc, 0)
            merged = {e["jd"]: e for e in json.loads(out.read_text())}
            self.assertEqual(set(merged), {"https://x/1", "https://x/old"})
            self.assertEqual(merged["https://x/old"]["fit_score"], 77.0)
            self.assertNotEqual(merged["https://x/1"]["fit_score"], 1.0)
            # A re-score must not drop ATS values added by the separate ATS pass.
            self.assertEqual(merged["https://x/1"]["ats_score"], 88.0)

    def test_salary_ignores_url_job_id_fragments(self):
        # Regression: SEEK job id 96365755 must not read as a $55k salary.
        text = ("URL: https://nz.seek.com/job/96365755\n"
                "What's your expected annual base salary?")
        self.assertEqual(__import__("common").extract_salary(text), (None, None))
        self.assertIsNone(m.salary_range(text)["jd_low"])
        self.assertEqual(__import__("common").extract_salary("Salary $80,000-$100,000 per annum"), (80000, 100000))

    def test_ats_phone_accepts_nz_grouping(self):
        # Regression: +64 210 123 4567 (3-digit group after country code) is a phone.
        import ats_score as ats
        self.assertTrue(ats.PHONE_RE.search("+64 210 123 4567 | jane.doe@example.com"))
        resume = ("JANE DOE\n+64 210 123 4567 jane.doe@example.com\n"
                  "Professional Summary\nExperience 2019-2024\nSQL reporting\nEducation\nAUT 2024\nSkills\nSQL Excel")
        result = ats.ats_score(resume, "Data Analyst SQL Excel reporting", "Data Analyst", {})
        self.assertNotIn("no phone number", result["format_issues"])
        self.assertEqual(result["components"]["format"], 10.0)

    def test_core_data_reporting_keywords_scan_and_match_only_verified(self):
        profile = {"skills": [], "ats": {}}
        jd = "Dashboards KPIs data accuracy data integrity data validation reconciliation stakeholder communication reporting"
        terms = __import__("common").jd_skill_terms(profile, jd)
        for keyword in ["dashboards", "kpis", "data accuracy", "data integrity", "data validation", "reconciliation", "stakeholder communication"]:
            self.assertIn(keyword, [t.lower() for t in terms])
