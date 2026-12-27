"""Zero-login public demo: paste JD + CV text, get the existing rubric score.

Everything here is pure in-memory computation. No files are read or written,
nothing is logged, no network calls are made (semantic/Ollama matching and
local Master CVs are disabled), and no account/login is needed. The Streamlit
page holds the pasted text only in the current browser session's Streamlit
session state; see PRIVACY_STATEMENT below (kept in sync with README).

Reuses:
- score.score_job: fit rubric (skills 40 | title 15 | seniority 15 | location 15 | salary 10 | rights 5)
- ats_score.ats_score: ATS-style rubric (hard skills 60 | title 10 | soft skills 10 | experience 10 | format 10)
- scam_flags.detect_scam_flags: heuristic posting flags (reasons shown, never blocks)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import ats_score as ats_mod  # noqa: E402
import common  # noqa: E402
import scam_flags  # noqa: E402
import score as scoring  # noqa: E402

PRIVACY_STATEMENT = (
    "Your pasted job description and CV are scored in memory for this page view only. "
    "This app does not save them to disk, a database or application logs, and does not send them "
    "to any external scoring or AI service. The inputs stay in your current Streamlit session state "
    "and disappear when the session ends. Streamlit Community Cloud, as the hosting platform, may "
    "keep short-lived infrastructure/server logs or metrics under its own policies; this app code "
    "does not log your CV or JD text. Nothing is saved on the public deployment, no login is needed, "
    "and no personal tracker data is read by this demo."
)

FIT_SIGNAL_INFO = {
    "skills": ("Skills match", 40.0, "Share of skills mentioned in the ad that also appear in your CV."),
    "title": ("Job title match", 15.0, "How closely the ad title matches your target titles (neutral 50% when no CV target title is given)."),
    "seniority": ("Seniority fit", 15.0, "Advertised seniority compared with the seniority detected in your CV."),
    "location": ("Location / work mode", 15.0, "Auckland/NZ location and remote/hybrid preference match (neutral 50% when not stated in the CV)."),
    "salary": ("Salary vs target", 10.0, "Advertised pay compared with your target salary (neutral 50% when not stated in the CV)."),
    "rights": ("Work rights / eligibility", 5.0, "Whether the ad's work-rights wording is compatible (neutral when neither side is explicit)."),
}

ATS_SIGNAL_INFO = {
    "hard_skills": ("Hard skills coverage", 60.0, "Weighted coverage of skills the ad asks for, measured against the CV text."),
    "job_title": ("Exact job title present", 10.0, "Whether the ad title (or all its main words) appears in the CV."),
    "soft_skills": ("Soft skills coverage", 10.0, "Share of soft skills mentioned in the ad that appear in the CV."),
    "experience": ("Experience check", 10.0, "Whether the ad's stated years requirement is within a normal CV range."),
    "format": ("CV format hygiene", 10.0, "Email, phone, core headings and dates present in the CV text."),
}

SAMPLE_CV = """Alex Morgan
Data Analyst | SQL, Python, Power BI, Excel, Reporting
Auckland, New Zealand | alex.morgan@example.com | +64 21 000 0000
Work rights: New Zealand citizen

Professional Summary
Data analyst with 3 years of experience turning operational data into dashboards and decisions for New Zealand teams. Strong in SQL, Power BI, Excel and stakeholder reporting.

Skills
SQL, Python, Power BI, Excel, Power Query, DAX, Data cleaning, Data visualisation, Dashboard design, Reporting, ETL, Git, Statistics, Stakeholder communication

Experience
Data Analyst, Example Logistics - Auckland (2022 - 2025)
- Built SQL and Power BI dashboards that replaced manual weekly reporting.
- Automated data cleaning and reconciliation in Python and Excel, improving reporting accuracy.
- Worked with operations and finance stakeholders to define KPIs and deliver monthly insights.

Education
Bachelor of Science in Statistics, University of Auckland (2018 - 2021)
"""

SAMPLE_JD = """Data Analyst - Kōwhai Analytics

About the role
We are looking for a Data Analyst to join our Auckland team (hybrid). You will build dashboards, automate reporting and help teams make decisions from data.

Key responsibilities
- Write SQL queries and maintain reporting datasets.
- Build Power BI dashboards and Excel reports for stakeholders.
- Clean, validate and reconcile data; use Python or Power Query for repeatable analysis.
- Present insights and work with non-technical stakeholders.

Requirements
- 2+ years of experience in a data or reporting role.
- Strong SQL, Excel and Power BI skills.
- Python and statistics experience preferred.
- Good communication and attention to detail.
- Right to work in New Zealand.

Salary: $85,000 - $105,000 per annum.
"""


def _detected_skills(cv_text: str) -> list[str]:
    found: list[str] = []
    for field_skills in common.FIELD_SKILLS.values():
        for skill in field_skills:
            if len(skill) < 2 or skill in found:
                continue
            if common.term_in(skill, cv_text):
                found.append(skill)
    for skill in common.SOFT_SKILLS:
        if skill not in found and common.term_in(skill, cv_text):
            found.append(skill)
    return found[:80]


def _detect_work_rights(cv_text: str) -> str:
    t = (cv_text or "").lower()
    if re.search(r"\b(?:needs?|requires?|seeking)\s+(?:visa\s+)?sponsorship\b", t):
        return "needs_sponsorship"
    if re.search(r"\bstudent\s+visa\b", t):
        return "student_visa"
    if re.search(r"\b(?:nz|new zealand)\s+(?:citizen|permanent resident|resident)\b|\bcitizen\b|\bpermanent resident\b", t):
        return "citizen"
    if re.search(r"\b(?:open|valid)\s+work\s+visa\b|\bwork\s+visa\b|\bpost[- ]study\s+work\s+visa\b", t):
        return "open_work_visa"
    if re.search(r"\b(?:unrestricted|full)\s+work\s+rights\b|\bright to work in new zealand\b", t):
        return "resident"
    return "unknown"


def profile_from_cv(cv_text: str) -> dict:
    """Build a neutral in-memory profile from the pasted CV text only."""
    skills = _detected_skills(cv_text or "")
    years = common.extract_years(cv_text or "")
    seniority = common.detect_seniority(cv_text or "")
    return {
        "skills": skills,
        "summary": (cv_text or "")[:6000],
        "seniority": seniority,
        "years_experience": years,
        # Not provided by a CV paste -> neutral rubric treatment (0.5/0.6),
        # stated plainly on the demo page rather than guessed.
        "target_titles": [],
        "locations": [],
        "work_modes": [],
        "salary_min": None,
        "work_rights": _detect_work_rights(cv_text or ""),
        "experience": [],
        "projects": [],
        "ats": {"field": "auto"},
    }


def _signals(components: dict, info: dict) -> list[dict]:
    rows = []
    for key, (label, weight, note) in info.items():
        earned = float(components.get(key, 0) or 0)
        rows.append({
            "signal": label,
            "key": key,
            "earned": round(earned, 1),
            "max": weight,
            "percent": round(100.0 * earned / weight, 1) if weight else 0.0,
            "explanation": note,
        })
    return rows


def evaluate(jd_text: str, cv_text: str, title: str = "", company: str = "") -> dict:
    """Score pasted CV + JD in memory using the existing scoring code.

    Performs no file I/O, no logging and no network calls. Returns a plain
    dict ready for display or JSON serialisation.
    """
    jd_text = str(jd_text or "").strip()
    cv_text = str(cv_text or "").strip()
    title = str(title or "").strip()
    company = str(company or "").strip()
    if not jd_text or not cv_text:
        return {"ok": False, "error": "Paste both a job description and CV text to score.", "in_memory_only": True}

    profile = profile_from_cv(cv_text)
    jd_title = title or _guess_title(jd_text)
    jd = {
        "title": jd_title,
        "company": company,
        "location": "",
        "text": jd_text,
        "source": "demo",
        "url": "",
    }
    fit = scoring.score_job(profile, jd, include_master_cvs=False, enable_semantic=False)
    ats = ats_mod.ats_score(cv_text, jd_text, jd_title, profile)
    scam = scam_flags.detect_scam_flags(jd_text, jd_title, company, "", "demo", fit.get("salary"))

    return {
        "ok": True,
        "in_memory_only": True,
        "privacy_statement": PRIVACY_STATEMENT,
        "fit": {
            "score": fit["fit_score"],
            "band": fit["band"],
            "signals": _signals(fit["components"], FIT_SIGNAL_INFO),
            "components": fit["components"],
            "matched_skills": fit.get("matched_skills", []),
            "missing_skills": fit.get("missing_skills", []),
            "required_missing": fit.get("required_missing", []),
            "eligibility": fit.get("eligibility", {}),
            "seniority": fit.get("seniority", {}),
            "salary": fit.get("salary", {}),
            "flags": fit.get("flags", []),
            "summary": fit.get("summary", ""),
        },
        "ats": {
            "score": ats["ats_score"],
            "band": ats["band"],
            "signals": _signals(ats["components"], ATS_SIGNAL_INFO),
            "components": ats["components"],
            "matched": ats.get("matched", []),
            "missing_can_add": ats.get("missing_can_add", []),
            "honest_gaps": ats.get("honest_gaps", []),
            "format_issues": ats.get("format_issues", []),
            "soft_skills_missing": ats.get("soft_skills_missing", []),
            "exact_title": ats.get("exact_title", False),
        },
        "scam_flags": scam["flags"],
        "scam_reasons": scam["reasons"],
        "notes": [
            "Fit and ATS scores are rule-based estimates from the text you pasted; they are not an employer's ATS result.",
            "The CV paste is treated as evidence only: skills found in it drive the fit score, while target title, location, salary target and work rights stay neutral unless stated in the CV.",
        ],
    }


def _guess_title(text: str) -> str:
    for line in (text or "").split("\n"):
        s = line.strip(" \t-|")
        if s and len(s) <= 100:
            return s
    return ""
