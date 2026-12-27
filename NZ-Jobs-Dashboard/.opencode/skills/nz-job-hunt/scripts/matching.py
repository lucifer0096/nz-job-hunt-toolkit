"""Matching & scoring improvements (Section 2).

- Split JD into required / preferred / nice-to-have sections
- Per-section skill matching + per-skill evidence citation (profile + CVs)
- Optional semantic matching via local Ollama embeddings; honest fallback
- Scoring calibration from real tracker outcomes; versioned rubric; no
  fabricated outcomes
- Salary range parsing + total rewards + optional benchmarks file
- NZ location + region + remote strength
- Work-rights + eligibility + clearance + licence + visa detection
- Seniority + years matching + title synonyms + role-family matching
- Role clustering + recommendations + skills matrix + upskilling
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import SENIORITY_ORDER, apply_or_alternatives, extract_salary, extract_years, normalize, term_in  # type: ignore

RUBRIC_VERSION = "1.0"

DEFAULT_WEIGHTS = {"skills": 40, "title": 15, "seniority": 15, "location": 15, "salary": 10, "rights": 5}

PREFERRED_MARKERS = re.compile(
    r"\b(preferred|nice to have|nice-to-have|desirable|desired|bonus|advantageous|beneficial|would be a bonus|is a plus|plus|ideally|optional|not required|not essential)\b",
    re.I,
)
NICE_MARKERS = re.compile(r"\b(nice to have|bonus|extra|optional|would be a bonus|is a plus)\b", re.I)
REQUIRED_MARKERS = re.compile(
    r"\b(required|must have|must|essential|key skills|what you need|what we.?re looking for|you.?ll need|minimum|about you)\b",
    re.I,
)

TITLE_SYNONYMS = {
    "data analyst": ["data analytics", "analytics analyst", "reporting analyst", "insights analyst", "BI analyst", "business intelligence analyst", "data reporting analyst"],
    "business analyst": ["business systems analyst", "systems analyst", "functional analyst", "process analyst", "product analyst", "solution analyst", "requirements analyst"],
    "business intelligence analyst": ["BI analyst", "data analyst", "reporting analyst", "analytics analyst", "Power BI analyst", "Tableau analyst"],
    "reporting analyst": ["reporting specialist", "report analyst", "data analyst", "analytics analyst"],
    "analytics consultant": ["analytics advisor", "data analytics consultant", "BI consultant"],
    "data specialist": ["data analyst", "data coordinator", "data officer"],
    "application specialist": ["application support", "applications analyst", "application analyst", "systems support", "technical support analyst"],
    "application support analyst": ["applications support", "support analyst", "technical support", "service desk analyst", "helpdesk analyst"],
    "systems analyst": ["business systems analyst", "solution analyst", "functional analyst", "technical analyst"],
    "technical business analyst": ["technical analyst", "IT business analyst", "integration analyst"],
    "implementation consultant": ["implementation specialist", "deployment consultant", "solution consultant", "project consultant", "onboarding specialist"],
    "implementation specialist": ["implementation consultant", "deployment specialist", "solution specialist"],
}

ROLE_FAMILIES = {
    "data analytics": ["data analyst", "business intelligence analyst", "reporting analyst", "analytics consultant", "data specialist", "insights", "statistics", "BI", "dashboard", "reporting", "SQL", "Power BI", "Tableau", "Excel", "Python", "R", "data quality", "metrics", "KPI", "forecasting", "visualisation", "visualization", "ETL"],
    "business analysis": ["business analyst", "systems analyst", "technical business analyst", "process", "requirements", "stakeholder", "SQL", "Excel", "Jira", "agile", "UAT", "BRD", "user stories", "solution", "implementation"],
    "application support": ["application specialist", "application support analyst", "systems analyst", "implementation consultant", "implementation specialist", "SAP", "Dynamics", "NetSuite", "ServiceNow", "Workday", "CRM", "ERP", "SaaS", "support", "configuration", "training", "UAT"],
    "implementation": ["implementation consultant", "implementation specialist", "project", "deployment", "onboarding", "training", "UAT", "go-live", "change management", "stakeholder", "data migration"],
}

CLEARANCE_MARKERS = [
    ("security_clearance", r"security clearance|secret clearance|confidential clearance|nv1|nv2|nv-1|nv-2|eligibility for security clearance"),
    ("police_check", r"police check|police vetting|safety check|character check"),
    ("nz_citizen", r"nz citizen|new zealand citizen|nz citizenship"),
    ("nz_resident", r"nz resident|new zealand resident|permanent resident"),
    ("work_visa", r"valid (work )?visa|open work visa|work rights|right to work"),
    ("no_sponsorship", r"no (visa )?sponsorship|unable to sponsor|cannot sponsor|sponsorship is not available"),
    ("drivers_licence", r"full driver.?s licence|driver.?s licence required|clean driver.?s licence"),
    ("forklift", r"forklift licence|forklift license"),
    ("defence_clearance", r"defence clearance|defense clearance|defence security"),
]


def find_preferred_marker(text: str):
    """Find requirement-preference marker, not location preference.

    Basketball NZ uses ``Wellington based (preferred)`` in its location line;
    that must not split required skills before ``Ideally, you will have``.
    """
    t = text or ""
    for match in PREFERRED_MARKERS.finditer(t):
        if match.group(0).lower() == "preferred":
            before = t[: match.start()].rstrip()
            after = t[match.end() :].lstrip()
            if before.endswith("(") and after.startswith(")"):
                continue
        return match
    return None


def split_jd_sections(text) -> dict:
    """Split rendered JD into required / preferred / nice-to-have sections."""
    t = (text or "").strip()
    if not t:
        return {"required": "", "preferred": "", "nice_to_have": ""}

    pref_m = find_preferred_marker(t)
    nice_m = NICE_MARKERS.search(t)

    if pref_m:
        required = t[: pref_m.start()]
        rest = t[pref_m.start():]
    else:
        return {"required": t, "preferred": "", "nice_to_have": ""}

    # Split preferred vs nice-to-have inside rest
    nice_rest_m = re.search(r"\b(nice to have|bonus|extra|optional)\b", rest[10:], re.I)
    if nice_rest_m:
        split_at = 10 + nice_rest_m.start()
        preferred = rest[:split_at]
        nice = rest[split_at:]
    else:
        preferred = rest
        nice = ""

    return {"required": required.strip(), "preferred": preferred.strip(), "nice_to_have": nice.strip()}


def _term_in(needle, haystack) -> bool:
    try:
        return term_in(needle, haystack or "")
    except Exception:
        return str(needle or "").lower() in str(haystack or "").lower()


def per_section_skills(profile: dict, jd_text: str) -> dict:
    """Match skills per JD section (required/preferred/nice)."""
    sections = split_jd_sections(jd_text or "")
    try:
        from common import jd_skill_terms, profile_skills  # type: ignore
    except Exception:
        profile_skills = lambda p: [str(s) for s in (p.get("skills") or [])]  # noqa
        def jd_skill_terms(p, t): return [s for s in profile_skills(p) if _term_in(s, t)]

    profile_skill_terms = profile_skills(profile)
    all_profile_text = _profile_all_text(profile)

    out = {}
    for section_name, section_text in sections.items():
        raw_demanded = jd_skill_terms(profile, section_text) if section_text else []
        raw_matched = [s for s in raw_demanded if _term_in(s, all_profile_text)]
        demanded, matched = apply_or_alternatives(raw_demanded, all_profile_text, section_text or "", raw_matched)
        missing = [s for s in demanded if s not in matched]
        out[section_name] = {"demanded": demanded, "matched": matched, "missing": missing}

    # section flags
    out["required_missing"] = out.get("required", {}).get("missing", [])
    out["preferred_missing"] = out.get("preferred", {}).get("missing", [])
    out["nice_to_have_missing"] = out.get("nice_to_have", {}).get("missing", [])
    return out


def _profile_all_text(profile: dict) -> str:
    chunks = [str(s) for s in (profile.get("skills") or [])]
    chunks.append(str(profile.get("summary", "")))
    for exp in profile.get("experience", []) or []:
        chunks.extend(str(b) for b in exp.get("bullets", []) or [])
        chunks.append(str(exp.get("title", "")))
    for proj in profile.get("projects", []) or []:
        chunks.append(str(proj.get("description", "")))
        chunks.extend(str(t) for t in proj.get("tech", []) or [])
    try:
        from score import _master_cv_text  # type: ignore
        cv = _master_cv_text()
        if cv:
            chunks.append(cv)
    except Exception:
        pass
    return "\n".join(chunks)


def evidence_for_skill(skill, profile: dict) -> dict:
    """Find supporting evidence lines for a skill in profile + master CVs."""
    if not skill:
        return {"skill": skill, "source": "", "snippet": "", "matched": False}
    profile_text = _profile_all_text(profile)
    sources = [("profile.json", profile_text)]
    try:
        from score import _master_cv_text  # type: ignore
        sources.append(("Master CVs", _master_cv_text() or ""))
    except Exception:
        pass
    for source, haystack in sources:
        if not haystack:
            continue
        for line in haystack.split("\n"):
            if _term_in(skill, line):
                return {"skill": skill, "source": source, "snippet": line.strip()[:180], "matched": True}
    return {"skill": skill, "source": "", "snippet": "", "matched": False}


def evidence_map(matched_skills, profile: dict) -> list[dict]:
    return [evidence_for_skill(s, profile) for s in (matched_skills or [])]


def ollama_available(host: str | None = None) -> bool:
    host = host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    try:
        import requests  # type: ignore
        r = requests.get(host + "/api/tags", timeout=1.5)
        return r.status_code == 200
    except Exception:
        return False


def ollama_embed(text: str, model: str = "nomic-embed-text", host: str | None = None):
    """Return embedding list or None; no error raised; no fabricated embeddings."""
    if not text:
        return None
    host = host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    try:
        import requests  # type: ignore
        r = requests.post(host + "/api/embeddings", json={"model": model, "prompt": text[:8000]}, timeout=20)
        if r.status_code != 200:
            return None
        data = r.json()
        emb = data.get("embedding")
        return emb if isinstance(emb, list) and emb else None
    except Exception:
        return None


def _cosine(a, b):
    try:
        import math
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(y * y for y in b))
        return dot / (na * nb) if na and nb else None
    except Exception:
        return None


def semantic_match(profile_text: str, jd_text: str, model: str = "nomic-embed-text") -> dict:
    """Semantic matching; returns honest availability + similarity (or None)."""
    if not ollama_available():
        return {"available": False, "similarity": None, "note": "Local Ollama not reachable; keyword matching only. Start Ollama + pull embedding model to enable."}
    a = ollama_embed(profile_text or "", model=model)
    b = ollama_embed(jd_text or "", model=model)
    if a is None or b is None:
        return {"available": False, "similarity": None, "note": f"Ollama reachable but embedding model '{model}' unavailable; keyword matching only. `ollama pull {model}`."}
    sim = _cosine(a, b)
    return {"available": sim is not None, "similarity": sim, "model": model, "note": "Cosine similarity on local Ollama embeddings; keyword scoring remains primary."}


def load_weights(workspace: str | Path | None = None) -> dict:
    ws = Path(workspace) if workspace else Path(".")
    for cand in [ws / "scoring_weights.json", Path("scoring_weights.json"), Path("NZ-Jobs-Dashboard/nz-job-hunt/scoring_weights.json")]:
        if cand.exists():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
                merged = dict(DEFAULT_WEIGHTS); merged.update({k: v for k, v in data.items() if k in DEFAULT_WEIGHTS})
                return merged
            except Exception:
                pass
    return dict(DEFAULT_WEIGHTS)


def scoring_rubric(workspace: str | Path | None = None) -> dict:
    return {"version": RUBRIC_VERSION, "weights": load_weights(workspace), "default_weights": DEFAULT_WEIGHTS}


def calibration_report(tracker_df: pd.DataFrame, min_applications: int = 5) -> dict:
    """Calibration from real tracker outcomes; no synthetic data."""
    if tracker_df is None or tracker_df.empty:
        return {"available": False, "reason": "no tracker rows", "version": RUBRIC_VERSION}
    status = tracker_df.get("Status", pd.Series(dtype="object")).fillna("").astype(str).str.strip().str.lower()
    applied_mask = status.isin(["submitted", "applied", "interview", "offer", "rejected", "unconfirmed", "skipped"])
    # 'skipped' not applied; refine applied statuses
    applied_mask = status.isin(["submitted", "applied", "interview", "offer", "rejected", "unconfirmed"])
    applied = tracker_df[applied_mask]
    if len(applied) < min_applications:
        return {
            "available": False,
            "reason": f"need at least {min_applications} real applications with outcomes; currently {len(applied)}",
            "version": RUBRIC_VERSION,
            "n_applications": int(len(applied)),
        }

    def _num(v):
        try: return float(v or 0)
        except Exception: return 0.0

    match = applied.get("Match Score", pd.Series(dtype="object")).apply(_num)
    ats = applied.get("ATS Score", pd.Series(dtype="object")).apply(_num)

    response_mask = status[applied_mask].isin(["interview", "offer", "rejected", "unconfirmed"])
    response_rate = float(response_mask.mean()) if len(response_mask) else None
    offer_mask = status[applied_mask].isin(["offer"])
    offer_rate = float(offer_mask.mean()) if len(offer_mask) else None

    # honest simple correlation if enough variance + outcomes
    correlation = None
    if len(applied) >= 10 and match.std() > 0:
        correlation = float(match.corr(response_mask.astype(float)))

    return {
        "available": True,
        "version": RUBRIC_VERSION,
        "n_applications": int(len(applied)),
        "avg_match_applied": float(match.mean()) if len(match) else None,
        "avg_ats_applied": float(ats.mean()) if len(ats) else None,
        "response_rate": response_rate,
        "offer_rate": offer_rate,
        "match_vs_response_correlation": correlation,
        "note": "Calibration reports only real tracker outcomes; no automatic weight changes without user approval.",
        "current_weights": load_weights(),
    }


def extract_total_rewards(text) -> dict:
    """Detect non-salary rewards honestly in JD text."""
    t = (text or "").lower()
    rewards = []
    for phrase in ["superannuation", "kiwisaver match", "employer kiwisaver", "bonus", "performance bonus", "annual bonus", "13th pay", "13th salary", "salary packaging", "car allowance", "wfh allowance", "home office", "study support", "professional development", "training budget", "wellness", "wellbeing days", "paid parental leave", "extra annual leave", "flexible hours", "flexible working", "hybrid", "remote", "pension", "medical", "dental", "health insurance", "gym", "stock options", "shares", "retirement matching"]:
        if phrase in t:
            rewards.append(phrase)
    return {"total_rewards": rewards, "has_extra_rewards": bool(rewards)}


def salary_range(text) -> dict:
    """Salary range extraction + original; no invented benchmarks."""
    low, high = extract_salary(text or "")
    return {"jd_low": low, "jd_high": high, "high_confidence": low is not None or high is not None}


def salary_benchmark(title, seniority="intermediate", location="", workspace=None) -> dict:
    """Optional local benchmarks file; honest 'Not specified' when absent."""
    ws = Path(workspace) if workspace else Path(".")
    benchmark_file = None
    for cand in [ws / "salary_benchmarks.json", Path("salary_benchmarks.json"), Path("NZ-Jobs-Dashboard/nz-job-hunt/salary_benchmarks.json")]:
        if cand.exists():
            benchmark_file = cand; break
    if benchmark_file is None:
        return {"available": False, "note": "No salary_benchmarks.json; no external benchmark used; nothing invented."}
    try:
        data = json.loads(benchmark_file.read_text(encoding="utf-8"))
    except Exception:
        return {"available": False, "note": "Could not read salary_benchmarks.json."}
    key_title = normalize(title or "")
    match = None
    for entry in data if isinstance(data, list) else []:
        if normalize(entry.get("title", "")) in key_title or key_title in normalize(entry.get("title", "")):
            match = entry; break
    if match is None:
        return {"available": False, "note": "No matching title in benchmarks."}
    return {"available": True, "benchmark": match, "source": str(benchmark_file)}


NZ_REGIONS = {
    "auckland": ["auckland", "tamaki makaurau", "newmarket", "ponsonby", "ponsonby", "mount eden", "cbd", "auckland cbd"],
    "wellington": ["wellington", "te whanganui-a-tara", "porirua", "lower hutt", "upper hutt", "petone", "kilbirnie"],
    "christchurch": ["christchurch", "otautahi", "canterbury", "lyttelton", "rangiora"],
    "hamilton": ["hamilton", "kirikiriroa", "waikato"],
    "tauranga": ["tauranga", "mount maunganui", "bay of plenty", "rotorua"],
    "dunedin": ["dunedin", "otautahi", "otago"],
    "palmerston north": ["palmerston north", "manawatu"],
    "napier": ["napier", "hastings", "hawke's bay", "hawkes bay"],
    "nelson": ["nelson", "tasman", "motueka"],
    "queenstown": ["queenstown", "wakatipu", "central otago", "lakes"],
    "northland": ["northland", "whangarei", "kerikeri"],
    "taranaki": ["taranaki", "new plymouth"],
    "invercargill": ["invercargill", "southland"],
}


def region_match(profile_locations, text) -> bool:
    text_n = normalize(text or "")
    for pref in [normalize(x) for x in (profile_locations or [])]:
        if not pref or pref in ("remote", "anywhere"): continue
        aliases = NZ_REGIONS.get(pref, [pref])
        if any(_term_in(a, text_n) for a in aliases):
            return True
    return False


def remote_strength(text, work_modes=None) -> str:
    t = normalize(text or "")
    if any(k in t for k in ["fully remote", "100% remote", "remote first", "work from anywhere", "work from home", "wfh", "remote anywhere in nz"]):
        return "remote-strong"
    if "remote" in t:
        return "remote-possible"
    if "hybrid" in t:
        return "hybrid"
    if "on-site" in t or "on site" in t or "in-office" in t or "in office" in t:
        return "on-site"
    return "not-specified"


def eligibility_details(profile: dict, jd_text: str) -> dict:
    """Richer NZ work-rights + eligibility + clearance + licence + sponsorship + visa."""
    t = normalize(jd_text or "")
    rights = normalize(str(profile.get("work_rights", "unknown")))
    clearance = [name for name, pattern in CLEARANCE_MARKERS if re.search(pattern, t, re.I)]

    details = {
        "nz_citizen_required": bool(re.search(CLEARANCE_MARKERS[2][1], t, re.I)),
        "nz_resident_required": bool(re.search(CLEARANCE_MARKERS[3][1], t, re.I)),
        "citizen_or_resident_required": bool(re.search(r"nz citizen or resident|nz citizen/resident|nz citizen|nz resident", t, re.I)),
        "work_rights_required": bool(re.search(r"right to work|work rights|valid (work )?visa|open work visa", t, re.I)),
        "sponsorship_unavailable": bool(re.search(r"no (visa )?sponsorship|unable to sponsor|cannot sponsor|sponsorship is not available", t, re.I)),
        "security_clearance_required": bool(re.search(CLEARANCE_MARKERS[0][1], t, re.I)),
        "police_check_required": bool(re.search(CLEARANCE_MARKERS[1][1], t, re.I)),
        "clearance_markers": clearance,
        "licences_required": [name for name in clearance if "licence" in name or "license" in name or name == "forklift" or name == "drivers_licence"],
        "your_work_rights": rights or "unknown",
        "explicit_gaps": [],
    }

    gaps = []
    if details["nz_citizen_required"] and rights != "citizen":
        gaps.append("NZ citizen required")
    if details["nz_resident_required"] and rights not in ("citizen", "resident"):
        gaps.append("NZ resident required")
    if details["citizen_or_resident_required"] and rights not in ("citizen", "resident", "open_work_visa"):
        gaps.append("NZ citizen/resident or existing right to work required")
    if details["sponsorship_unavailable"] and rights in ("needs_sponsorship", "student_visa", "unknown", ""):
        gaps.append("No visa sponsorship")
    if details["work_rights_required"] and rights in ("needs_sponsorship", "student_visa", "unknown", ""):
        gaps.append("Valid work rights / visa required")
    if details["security_clearance_required"]:
        gaps.append("Security clearance required")
    if details["police_check_required"]:
        gaps.append("Police check required")
    details["explicit_gaps"] = gaps
    return details


def seniority_years(profile: dict, jd_text: str, jd_title: str = "") -> dict:
    ad_years = extract_years(jd_text or "")
    profile_years = profile.get("years_experience")
    try:
        profile_years_i = int(profile_years) if profile_years is not None else None
    except Exception:
        profile_years_i = None
    profile_seniority = str(profile.get("seniority", "intermediate") or "intermediate").lower()
    jd_level = ""  # detect
    try:
        from common import detect_seniority  # type: ignore
        jd_level = detect_seniority(jd_title or jd_text or "")
    except Exception:
        jd_level = "intermediate"

    years_match = None
    if ad_years and profile_years_i is not None:
        years_match = profile_years_i + 1 >= ad_years
        match_ratio = min(1.0, (profile_years_i + 1) / max(ad_years, 1))
    else:
        match_ratio = 0.5

    return {
        "ad_level": jd_level,
        "you_level": profile_seniority,
        "ad_years_required": ad_years,
        "your_years": profile_years_i,
        "years_meet": years_match,
        "match_ratio": match_ratio,
    }


def normalize_title(title) -> str:
    t = normalize(title or "")
    t = re.sub(r"\b(senior|snr|junior|jr|intermediate|lead|principal|contract|fixed term|permanent|part time|full time)\b", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def title_synonyms(title) -> list[str]:
    base = normalize_title(title or "").lower()
    for key, syns in TITLE_SYNONYMS.items():
        if key in base or base in key or any(s.lower() in base for s in syns):
            return [key] + syns
    return [base] if base else []


def title_family(title) -> str:
    t = (title or "").lower()
    for fam, keywords in ROLE_FAMILIES.items():
        if any(k in t for k in keywords):
            return fam
    return "other"


def recommendations(df: pd.DataFrame, min_count: int = 2, top_n: int = 15) -> dict:
    """Role clustering + recommendations + skills matrix + upskilling."""
    if df is None or df.empty:
        return {"recurring_titles": [], "upskilling": [], "related_roles": [], "skills_matrix": [], "note": "no data"}

    titles = df.get("Job Title", pd.Series(dtype="object")).fillna("").astype(str)
    titles = titles[(titles.str.strip() != "") & (titles.str.lower() != "nan")]

    norm_titles = titles.map(normalize_title)
    recurring_titles = norm_titles.value_counts().head(top_n).rename_axis("title").reset_index(name="roles").to_dict("records")

    match_skills_col = df.get("Match Skills", pd.Series(dtype="object")).astype(str)
    missing_skills_col = df.get("Missing Skills", pd.Series(dtype="object")).astype(str)
    required_missing_col = df.get("Required Missing", pd.Series(dtype="object")).astype(str)

    def tokens(series):
        out = []
        for cell in series:
            if not cell or str(cell).lower() == "nan": continue
            out.extend(s.strip() for s in str(cell).split(",") if s.strip())
        return out

    matched_tokens = tokens(match_skills_col)
    missing_tokens = tokens(missing_skills_col)
    required_tokens = tokens(required_missing_col)

    skills_matrix = sorted(
        [
            {"skill": k, "matched_roles": int(v)} for k, v in pd.Series(matched_tokens).value_counts().head(top_n * 2).items()
        ],
        key=lambda x: x["matched_roles"], reverse=True,
    ) if matched_tokens else []

    upskilling = []
    if missing_tokens:
        miss_counts = pd.Series(missing_tokens).value_counts().head(top_n)
        for skill, n in miss_counts.items():
            if n >= min_count:
                upskilling.append({
                    "skill": skill,
                    "missing_in_roles": int(n),
                    "required_in_roles": int(pd.Series(required_tokens).value_counts().get(skill, 0)) if required_tokens else 0,
                    "note": "Recurring in listings; verify any learning suggestion against your actual gap before investing time.",
                })

    # Related roles by shared normalized-token overlap
    related_roles = []
    title_token_sets = {}
    for title in titles.head(200):
        key = normalize_title(title)
        tokens_set = {w for w in key.split() if len(w) > 2}
        title_token_sets[key] = title_token_sets.get(key, set()) | tokens_set
    keys = list(title_token_sets.keys())
    for i, a in enumerate(keys[:50]):
        for b in keys[i + 1:]:
            shared = title_token_sets[a] & title_token_sets[b]
            if shared:
                related_roles.append({"role": a, "related_to": b, "shared": sorted(shared)[:5], "shared_count": len(shared)})
    related_roles.sort(key=lambda x: x["shared_count"], reverse=True)
    related_roles = related_roles[:top_n]

    # Family clustering
    families = titles.map(title_family).value_counts().head(top_n)
    family_rows = [{"family": k, "roles": int(v)} for k, v in families.items()]

    return {
        "recurring_titles": recurring_titles,
        "skills_matrix": skills_matrix,
        "upskilling": upskilling,
        "related_roles": related_roles,
        "role_families": family_rows,
        "note": "Derived from scanned listings + scoring; suggestions are not promises; upskilling recommendations are honest starting points, not invented qualifications.",
    }
