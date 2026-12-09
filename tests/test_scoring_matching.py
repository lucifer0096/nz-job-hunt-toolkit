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
