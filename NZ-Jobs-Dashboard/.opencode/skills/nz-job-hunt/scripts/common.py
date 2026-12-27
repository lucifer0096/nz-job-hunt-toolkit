"""Shared helpers for the NZ job-hunt scripts: profile loading, text matching,
skill vocabularies, and light JD parsing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

# ---------------------------------------------------------------------------
# Vocabularies
# ---------------------------------------------------------------------------

SOFT_SKILLS = [
    "communication", "teamwork", "collaboration", "stakeholder engagement",
    "stakeholder management", "problem solving", "attention to detail",
    "time management", "ownership", "initiative", "leadership",
    "critical thinking", "adaptability", "interpersonal", "presentation",
    "written communication", "verbal communication", "customer service",
    "organised", "organized", "reliable", "multi-project", "multiple projects",
]

FIELD_SKILLS = {
    "data": [
        "sql", "python", "excel", "power bi", "tableau", "r", "snowflake",
        "databricks", "dbt", "azure", "aws", "gcp", "etl", "elt",
        "data warehouse", "data modelling", "data modeling", "dax",
        "power query", "git", "airflow", "spark", "kafka", "statistics",
        "machine learning", "pandas", "numpy", "looker", "qlik", "sas",
        "research",
        "spss", "vba", "alteryx", "power automate", "sharepoint", "jira",
        "agile", "scrum", "data governance", "data quality", "forecasting",
        "a/b testing", "regression", "dashboard", "visualisation",
        "visualization", "reporting", "data analysis", "data cleaning",
        "predictive modelling", "predictive modeling", "bigquery",
        "redshift", "postgresql", "mysql", "sql server", "ssis", "ssrs",
        "power pivot", "google analytics", "streamlit", "plotly",
        "microsoft excel", "microsoft power bi", "powerbi", "google sheets",
        "spreadsheet", "spreadsheets", "kpi", "kpis", "key performance indicators",
        "dashboards", "data insights", "business intelligence", "reports",
        "kpi reports", "management reporting", "operational reporting", "business reporting",
        "stakeholder communication", "communication", "written communication",
        "verbal communication", "problem solving", "data accuracy", "data integrity",
        "data validation", "reconciliation", "data reconciliation",
    ],
    "software": [
        "python", "java", "javascript", "typescript", "react", "node",
        "c#", ".net", "go", "rust", "sql", "docker", "kubernetes", "aws",
        "azure", "gcp", "git", "ci/cd", "rest", "graphql", "api",
        "microservices", "testing", "unit testing", "agile", "scrum",
        "terraform", "linux", "html", "css", "django", "flask", "fastapi",
        "spring", "angular", "vue", "postgresql", "mongodb", "redis",
        "kafka", "rabbitmq", "devops", "security", "oauth",
    ],
    "nursing": [
        "patient assessment", "medication administration", "wound care",
        "infection control", "clinical documentation", "care planning",
        "vital signs", "iv therapy", "catheter", "manual handling",
        "falls prevention", "pressure injury", "restraint", "triage",
        "post-operative", "aged care", "mental health", "palliative",
        "first aid", "cpr", "hcai", "medication safety", "person-centred care",
        "patient education", "discharge planning", "epic", "medchart",
    ],
    "general": [],
}

SKILL_ALIASES = {
    "problem solving": ["problem-solving", "solving problems", "problem solver"],
    "organised": ["organized", "organisation skills", "organization skills"],
    "communication": ["written communication", "verbal communication", "stakeholder communication"],
    "written communication": ["written and verbal communication", "strong written and verbal communication", "written communication skills"],
    "verbal communication": ["written and verbal communication", "verbal communication skills"],
    "power bi": ["microsoft power bi", "powerbi"],
    "excel": ["microsoft excel", "ms excel"],
    "data validation": ["validation", "data reconciliation"],
    "data accuracy": ["accuracy", "data integrity"],
    "reporting": ["report", "reports", "reporting tools", "reporting processes"],
    "dashboards": ["dashboard", "dashboard development", "dashboard reporting"],
}


SENIORITY_ORDER = [
    "intern", "graduate", "junior", "intermediate", "senior",
    "lead", "principal", "manager", "head", "director",
]

# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def normalize(text: str) -> str:
    if text is None:
        return ""
    try:
        if text != text:  # NaN / NaT from pandas tracker or gold rows
            return ""
    except Exception:
        pass
    text = str(text).lower().replace("\u2019", "'").replace("\u2013", "-")
    text = text.replace("\u2014", "-").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _term_in_single(term: str, text: str) -> bool:
    term = normalize(term)
    if not term:
        return False
    text = normalize(text)
    body = re.escape(term).replace(r"\ ", r"\s+")
    left = r"(?<![a-z0-9])" if term[0].isalnum() else ""
    right = r"(?![a-z0-9])" if term[-1].isalnum() else ""
    return re.search(left + body + right, text) is not None


def term_in(term: str, text: str) -> bool:
    """Whole-word/phrase match + verified-equivalent synonym aliases.

    Aliases match wording only; callers still verify whether the concept is
    actually evidenced in profile / master CV before adding a match.
    """
    key = normalize(term)
    if not key:
        return False
    candidates = [key] + SKILL_ALIASES.get(key, [])
    return any(_term_in_single(candidate, text) for candidate in candidates)


def unique(seq):
    seen, out = set(), []
    for item in seq:
        key = normalize(item)
        if key and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def detect_seniority(text: str) -> str:
    t = normalize(text)
    for level in reversed(SENIORITY_ORDER):
        if re.search(rf"\b{re.escape(level)}\b", t):
            return level
    return "intermediate"


WORD_NUMS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "fifteen": 15, "twenty": 20,
}


def extract_years(text: str) -> int | None:
    t = normalize(text)
    t = re.sub(
        r"\b(" + "|".join(WORD_NUMS) + r")\b(?=\s*\+?\s*(?:-|to)?\s*(?:\d+\s*)?years?)",
        lambda m: str(WORD_NUMS[m.group(1)]),
        t,
    )
    matches = re.findall(r"(\d{1,2})\s*\+?\s*(?:-|to)?\s*(\d{1,2})?\s*years?", t)
    values = []
    for low, high in matches:
        values.append(int(low))
        if high:
            values.append(int(high))
    return min(values) if values else None


SALARY_RE = re.compile(
    r"(?:nzd|nz\$|\$)?\s*(?P<low>\d{2,3})(?:,(?P<low_k>\d{3}))?(?P<low_k2>k)?"
    r"(?:\s*(?:-|to)\s*(?:nzd|nz\$|\$)?\s*(?P<high>\d{2,3})(?:,(?P<high_k>\d{3}))?(?P<high_k2>k)?)?",
    re.I,
)


def _amount(num: str, thousands: str | None, k: str | None) -> int:
    if thousands:
        return int(num + thousands)
    value = int(num)
    if k or len(num) == 2:
        return value * 1000
    return value


def extract_salary(text: str) -> tuple[int | None, int | None]:
    """Return (low, high) annual NZD values if a plausible salary is found."""
    t = normalize(text or "")
    # Numeric fragments in URLs, IDs + rendered-page metadata are not pay.
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"(?i)(?:title|company|location|employment|url):\s*\S*(?:\s|$)", " ", t)
    t = re.sub(r"(?i)^(?:title|company|location|employment|url):.*$", "", t)
    t = re.sub(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", " ", t)
    if not re.search(r"\b(salary|remuneration|pay|package|per annum|p\.a\.|nzd|rate)\b", t):
        return None, None
    candidates = []
    for m in SALARY_RE.finditer(t):
        low = _amount(m.group("low"), m.group("low_k"), m.group("low_k2"))
        high = None
        if m.group("high"):
            high = _amount(m.group("high"), m.group("high_k"), m.group("high_k2"))
        if 30_000 <= low <= 400_000:
            candidates.append((low, high))
    if not candidates:
        return None, None
    low = min(c[0] for c in candidates)
    highs = [c[1] for c in candidates if c[1]]
    return low, (max(highs) if highs else None)


# ---------------------------------------------------------------------------
# File loading
# ---------------------------------------------------------------------------

def load_profile(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    data.setdefault("skills", [])
    data.setdefault("target_titles", data.get("roles", []))
    data.setdefault("locations", [])
    data.setdefault("never_claim", [])
    data.setdefault("work_rights", "unknown")
    data.setdefault("seniority", "intermediate")
    data.setdefault("ats", {})
    return data


def load_jd(path: str | Path) -> dict:
    path = Path(path)
    if path.suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    text = path.read_text(encoding="utf-8", errors="replace")
    meta = {"title": "", "company": "", "location": "", "salary": "", "url": ""}
    body_lines = []
    for line in text.splitlines():
        m = re.match(r"^(Title|Company|Location|Salary|Employment|URL):\s*(.*)$", line)
        if m and not body_lines:
            meta[m.group(1).lower()] = m.group(2).strip()
        elif line.strip() == "-" * 72:
            continue
        else:
            body_lines.append(line)
    meta["text"] = "\n".join(body_lines).strip()
    return meta


def profile_skills(profile: dict) -> list[str]:
    return unique([str(s) for s in profile.get("skills", []) if str(s).strip()])


def field_for(profile: dict, jd_text: str) -> str:
    field = str(profile.get("ats", {}).get("field", "auto")).lower()
    if field and field != "auto":
        return field if field in FIELD_SKILLS else "general"
    t = normalize(jd_text)
    if any(term_in(k, t) for k in ["registered nurse", "patient", "clinical", "wound", "medication"]):
        return "nursing"
    if any(term_in(k, t) for k in ["developer", "software engineer", "react", "api", "backend", "frontend"]):
        return "software"
    if any(term_in(k, t) for k in [
        "data", "analyst", "analytics", "bi", "sql", "dashboard", "dashboards",
        "excel", "google sheets", "microsoft excel", "spreadsheet", "spreadsheets",
        "kpi", "kpis", "key performance indicators", "reporting", "reports",
    ]):
        return "data"
    return "general"




def clean_jd_text(jd_text: str) -> str:
    """Remove rendered-page noise while preserving actual job-description text."""
    t = jd_text or ""
    # SEEK + other rendered pages append page chrome / report controls after ad.
    tail_markers = [
        "Unlock job insights",
        "Unlock Job Insights",
        "Report this job advert",
        "Report this job ad",
        "Report job advert",
        "Career Advice",
    ]
    tail_positions = [pos for marker in tail_markers if (pos := t.find(marker)) >= 0]
    if tail_positions:
        t = t[: min(tail_positions)]
    noise_prefixes = (
        "report this job",
        "your email address",
        "reason for reporting job",
        "additional comments",
        "to help fast track investigation",
        "be careful",
    )
    lines = [line for line in t.splitlines() if not line.strip().lower().startswith(noise_prefixes)]
    return "\n".join(lines).strip()

def jd_skill_terms(profile: dict, jd_text: str) -> list[str]:
    """Skills the ad appears to demand: profile skills + field vocabulary found in the ad."""
    scan_text = clean_jd_text(jd_text)
    terms = []
    for skill in profile_skills(profile):
        if term_in(skill, scan_text):
            terms.append(skill)
    field = field_for(profile, scan_text)
    for skill in SOFT_SKILLS + FIELD_SKILLS.get(field, []):
        if term_in(skill, scan_text):
            terms.append(skill)
    extra = profile.get("ats", {}).get("hard_skills", [])
    if isinstance(extra, dict):
        extra = list(extra.keys())
    for skill in extra:
        if term_in(skill, scan_text):
            terms.append(skill)
    ignore = {normalize(x) for x in profile.get("ats", {}).get("ignore_keywords", [])}
    return [t for t in unique(terms) if normalize(t) not in ignore]


OR_ALTERNATIVE_GROUPS = [
    ["excel", "google sheets"],
    ["power bi", "tableau"],
    ["research", "reporting"],
]


def _norm_key(text: str) -> str:
    return normalize(text)


def apply_or_alternatives(
    demanded: list[str],
    source_text: str,
    jd_text: str,
    matched: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Count a verified OR requirement once while preserving match evidence.

    Only applies when an alternatives group has at least two members scanned
    from JD and JD contains ``or``. ``matched`` output retains all verified
    keywords separately in callers; this return value is for requirement
    scoring + missing output.
    """
    result_demanded = list(demanded)
    result_matched = list(matched if matched is not None else [s for s in result_demanded if term_in(s, source_text)])
    original_matched = list(result_matched)
    t = jd_text or ""

    for group in OR_ALTERNATIVE_GROUPS:
        group_keys = {_norm_key(alt) for alt in group}
        present = [alt for alt in group if _norm_key(alt) in {_norm_key(s) for s in result_demanded}]
        if len(present) < 2:
            continue
        or_clauses = [part for part in re.split(r"[.!?;\n]+", t) if re.search(r"\bor\b", part, re.I)]
        has_or_alternatives = any(
            sum(1 for alt in group if term_in(alt, clause)) >= 2
            for clause in or_clauses
        )
        if not has_or_alternatives:
            continue
        matched_keys = {_norm_key(s) for s in original_matched}
        verified_alts = [alt for alt in group if _norm_key(alt) in matched_keys]
        retained_alt = verified_alts[0] if verified_alts else present[0]
        retained_keyword = next((s for s in result_demanded if _norm_key(s) == _norm_key(retained_alt)), retained_alt)
        result_demanded = [s for s in result_demanded if _norm_key(s) not in group_keys] + [retained_keyword]
        result_matched = [s for s in result_matched if _norm_key(s) not in group_keys] + ([retained_keyword] if _norm_key(retained_alt) in matched_keys else [])
    return result_demanded, result_matched


def required_section(jd_text: str) -> str:
    """Text before a preferred / nice-to-have marker counts as required.

    Parenthetical location preferences such as ``Wellington based (preferred)``
    are not requirement-section markers.
    """
    t = jd_text or ""
    pattern = re.compile(
        r"\b(preferred|nice to have|nice-to-have|desirable|desired|bonus|advantageous|beneficial|would be a bonus|is a plus|plus|ideally|optional|not required|not essential)\b",
        re.I,
    )
    for match in pattern.finditer(t):
        if match.group(0).lower() == "preferred":
            before = t[: match.start()].rstrip()
            after = t[match.end() :].lstrip()
            if before.endswith("(") and after.startswith(")"):
                continue
        return t[: match.start()]
    return t


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]
