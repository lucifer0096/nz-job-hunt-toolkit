"""Rules-based fit score for a job ad against your profile.

This is deliberately model-free: it runs offline, instantly, and gives the same
answer every time. The agent can add a short narrative on top, but the number
itself is reproducible.

    python score.py --profile ../profile.json --jd ../jds/role.txt
    python score.py --profile ../profile.json --jd ../jds --out scores.json

Score (0-100):
    skills 40 | title 15 | seniority 15 | location 15 | salary 10 | rights 5
Eligibility failures cap the score at 45 and are reported as a gate, not hidden.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

from common import (
    SENIORITY_ORDER,
    detect_seniority,
    extract_salary,
    extract_years,
    jd_skill_terms,
    load_jd,
    load_profile,
    normalize,
    profile_skills,
    required_section,
    term_in,
    unique,
    apply_or_alternatives,
)
import scam_flags as _scam_flags

WEIGHTS = {"skills": 40, "title": 15, "seniority": 15, "location": 15, "salary": 10, "rights": 5}

LOCATION_ALIASES = {
    "auckland": ["auckland", "tamaki makaurau"],
    "wellington": ["wellington", "porirua", "lower hutt", "upper hutt"],
    "christchurch": ["christchurch", "canterbury", "otautahi"],
    "hamilton": ["hamilton", "waikato"],
    "tauranga": ["tauranga", "mount maunganui", "bay of plenty"],
    "dunedin": ["dunedin", "otago"],
    "palmerston north": ["palmerston north", "manawatu"],
    "napier": ["napier", "hastings", "hawke's bay", "hawkes bay"],
    "nelson": ["nelson", "tasman"],
    "queenstown": ["queenstown", "lakes district", "central otago"],
}

ELIGIBILITY_MARKERS = [
    ("citizen_or_resident", r"nz citizen|new zealand citizen|permanent resident|nz resident|right to work in new zealand|legally entitled to work in new zealand"),
    ("no_sponsorship", r"no (visa )?sponsorship|unable to sponsor|cannot sponsor|sponsorship is not available"),
    ("must_have_visa", r"valid (work )?visa|open work visa|work rights"),
]



def _find_master_cvs_dir() -> Path | None:
    """Locate a 'Master CVs' folder containing reference CVs (.docx/.md/.txt/.html/.pdf)."""
    env = os.environ.get("NZ_MASTER_CVS")
    if env and Path(env).is_dir():
        return Path(env)

    search_roots = []
    try:
        search_roots.extend(Path(__file__).resolve().parents)
    except Exception:
        pass
    try:
        search_roots.extend(Path.cwd().parents)
        search_roots.append(Path.cwd())
    except Exception:
        pass

    names = ["Master CVs", "Master CVs", "CVs", "CVs", "CV", "cv", "Resumes", "resumes"]
    for root in search_roots:
        for name in names:
            cand = root / name
            if cand.is_dir():
                return cand
    return None


def _read_docx(path: Path) -> str:
    """Extract paragraph + table text from a .docx file."""
    try:
        from docx import Document
    except ImportError:
        return ""
    try:
        doc = Document(str(path))
    except Exception:
        return ""
    parts: list[str] = []
    for p in doc.paragraphs:
        if p.text.strip():
            parts.append(p.text.strip())
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    parts.append(cell.text.strip())
    return "\n".join(parts)


def _read_cv_file(path: Path) -> str:
    """Read a single master CV / reference file to plain text."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".docx":
            return _read_docx(path)
        if suffix in {".md", ".txt", ".markdown"}:
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix in {".html", ".htm"}:
            raw = path.read_text(encoding="utf-8", errors="ignore")
            return re.sub(r"<[^>]+>", " ", raw)
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader  # type: ignore
                reader = PdfReader(str(path))
                return "\n".join((page.extract_text() or "") for page in reader.pages)
            except Exception:
                return ""
    except Exception:
        return ""
    return ""


@lru_cache(maxsize=1)
def _master_cv_text() -> str:
    """Combined text of all master CVs in the 'Master CVs' folder (for fit checks)."""
    cv_dir = _find_master_cvs_dir()
    if cv_dir is None:
        return ""
    chunks: list[str] = []
    try:
        files = sorted(cv_dir.iterdir())
    except Exception:
        return ""
    for p in files:
        if not p.is_file():
            continue
        if p.name.startswith("~$"):
            continue
        if p.suffix.lower() in {".docx", ".md", ".txt", ".markdown", ".html", ".htm", ".pdf"}:
            lowered_name = p.name.lower()
            if lowered_name.startswith("readme"):
                continue
            if any(marker in lowered_name for marker in ["cover-letter", "cover letter", "cover_letter"]):
                continue   # reference letters are not master CV evidence
            text = _read_cv_file(p)
            if text.strip():
                chunks.append(f"--- MASTER CV: {p.name} ---\n{text}")
    return "\n\n".join(chunks)


def master_cv_text() -> str:
    """Public accessor for combined master CV text (for scoring + UI display)."""
    return _master_cv_text()


def master_cv_files() -> list[Path]:
    """List master CV files in the discovered 'Master CVs' folder."""
    cv_dir = _find_master_cvs_dir()
    if cv_dir is None:
        return []
    try:
        return sorted(
            p for p in cv_dir.iterdir()
            if p.is_file() and not p.name.startswith("~$") and p.suffix.lower() in {".docx", ".md", ".txt", ".markdown", ".html", ".htm", ".pdf"}
        )
    except Exception:
        return []

def _profile_text(profile: dict, include_master_cvs: bool = True) -> str:
    chunks = list(profile_skills(profile))
    chunks.append(profile.get("summary", ""))
    for exp in profile.get("experience", []):
        chunks.extend(str(b) for b in exp.get("bullets", []))
        chunks.append(str(exp.get("title", "")))
    for proj in profile.get("projects", []):
        chunks.append(str(proj.get("description", "")))
        chunks.extend(str(t) for t in proj.get("tech", []))
    # Append master CV reference text for fit checks (Master CVs folder if present).
    # Callers such as the public zero-login demo pass include_master_cvs=False so
    # they only evaluate text supplied in the current session.
    if include_master_cvs:
        try:
            cv_text = _master_cv_text()
            if cv_text:
                chunks.append(cv_text)
        except Exception:
            pass
    return "\n".join(chunks)


def _title_match(jd_title: str, targets: list[str]) -> tuple[float, list[str]]:
    if not jd_title or not targets:
        return 0.5, []
    jd = normalize(jd_title)
    hits = [t for t in targets if term_in(t, jd)]
    if hits:
        return 1.0, hits
    # partial: share meaningful tokens
    stop = {"the", "and", "of", "a", "an", "for", "in", "with", "senior", "junior", "lead"}
    jd_tokens = {w for w in jd.replace("-", " ").split() if len(w) > 2 and w not in stop}
    best = 0.0
    for t in targets:
        t_tokens = {w for w in normalize(t).replace("-", " ").split() if len(w) > 2 and w not in stop}
        if jd_tokens and t_tokens:
            best = max(best, len(jd_tokens & t_tokens) / len(jd_tokens | t_tokens))
    return (0.6 if best >= 0.4 else 0.0), []


def _seniority_score(jd_level: str, profile_level: str) -> float:
    """Seniority fit ratio. Asymmetric from 22 Dec 2026 (Rahul): ads senior
    to the profile lose points faster than ads junior to it, because a
    senior-titled panel filters on the title while junior ads stay
    attainable. Weights unchanged (seniority still 15)."""
    from common import SENIORITY_ORDER
    try:
        jd_i = SENIORITY_ORDER.index(jd_level)
        pr_i = SENIORITY_ORDER.index(profile_level)
    except ValueError:
        return 0.5
    diff = jd_i - pr_i
    if diff == 0:
        return 1.0
    if diff > 0:  # ad senior to profile
        return {1: 0.45, 2: 0.2, 3: 0.05}.get(diff, 0.0)
    return {-1: 0.85, -2: 0.65, -3: 0.45}.get(diff, 0.3)


def _location_score(profile: dict, jd_text: str, jd_location: str) -> float:
    text = normalize(f"{jd_location} {jd_text}")
    prefs = [normalize(x) for x in profile.get("locations", [])]
    work_modes = [normalize(x) for x in profile.get("work_modes", [])]

    for pref in prefs:
        if pref in {"remote", "anywhere"}:
            continue
        aliases = LOCATION_ALIASES.get(pref, [pref])
        if any(term_in(a, text) for a in aliases):
            return 1.0

    is_remote = any(term_in(x, text) for x in ["remote", "work from home", "wfh", "anywhere in nz"])
    if is_remote:
        return 1.0 if ("remote" in work_modes or not work_modes) else 0.6

    if any(term_in(x, text) for x in ["hybrid"]):
        return 0.8 if ("hybrid" in work_modes or not work_modes) else 0.6

    if not jd_location and not prefs:
        return 0.5
    return 0.3


def _salary_score(profile: dict, jd_text: str) -> tuple[float, dict]:
    # Never interpret numeric fragments in URLs / rendered-page metadata as pay.
    salary_text = re.sub(r"https?://\S+", " ", jd_text or "")
    salary_text = re.sub(r"(?im)^(?:Title|Company|Location|Employment|URL):.*$", "", salary_text)
    salary_text = re.sub(r"(?im)^(?:Title|Company|Location|Employment|URL):\s*", "", salary_text)
    salary_text = re.sub(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", " ", salary_text)
    low, high = extract_salary(salary_text)
    target = profile.get("salary_min")
    info = {"jd_low": low, "jd_high": high, "target": target}
    if not target:
        return 0.5, info
    if low is None:
        return 0.5, info
    if low >= target:
        return 1.0, info
    if high and high >= target:
        return 0.6, info
    return 0.0, info


def _eligibility(profile: dict, jd_text: str) -> dict:
    t = normalize(jd_text)
    rights = normalize(str(profile.get("work_rights", "unknown")))
    found = [(name, re.search(pattern, t)) for name, pattern in ELIGIBILITY_MARKERS]
    active = [name for name, m in found if m]
    reasons = []

    needs_sponsorship = rights in {"needs_sponsorship", "student_visa", "unknown"}
    if "no_sponsorship" in active:
        reasons.append("Ad says no visa sponsorship")
        if needs_sponsorship:
            return {"status": "fail", "reasons": reasons}
    if "citizen_or_resident" in active:
        reasons.append("Ad asks for NZ citizen/resident or existing right to work")
        if rights in {"citizen", "resident", "open_work_visa"}:
            return {"status": "pass", "reasons": reasons}
        if needs_sponsorship:
            return {"status": "fail", "reasons": reasons}
    if "must_have_visa" in active and rights in {"citizen", "resident", "open_work_visa"}:
        return {"status": "pass", "reasons": reasons}
    if active:
        return {"status": "check", "reasons": reasons}
    return {"status": "unknown", "reasons": []}


def score_job(profile: dict, jd: dict, include_master_cvs: bool = True, enable_semantic: bool = True) -> dict:
    jd_text = jd.get("text", "") or ""
    jd_title = jd.get("title", "") or ""
    profile_text = _profile_text(profile, include_master_cvs=include_master_cvs)

    demanded = jd_skill_terms(profile, jd_text)
    required_text = required_section(jd_text)
    matched = [s for s in demanded if term_in(s, profile_text)]   # all verified keyword matches for CV insertion
    scoring_demanded, scoring_matched = apply_or_alternatives(demanded, profile_text, jd_text, matched)
    missing = [s for s in scoring_demanded if s not in scoring_matched]   # OR-aware unmet requirements
    required_missing = [s for s in missing if term_in(s, required_text)]
    coverage = len(scoring_matched) / len(scoring_demanded) if scoring_demanded else 0.5

    title_ratio, title_hits = _title_match(jd_title, profile.get("target_titles", []))
    jd_level = detect_seniority(jd_title or jd_text)
    seniority_ratio = _seniority_score(jd_level, str(profile.get("seniority", "intermediate")))
    location_ratio = _location_score(profile, jd_text, jd.get("location", ""))
    salary_ratio, salary_info = _salary_score(profile, f"{jd.get('salary','')} {jd_text}")
    eligibility = _eligibility(profile, jd_text)
    rights_ratio = {"pass": 1.0, "unknown": 0.6, "check": 0.5, "fail": 0.0}[eligibility["status"]]

    components = {
        "skills": round(WEIGHTS["skills"] * coverage, 1),
        "title": round(WEIGHTS["title"] * title_ratio, 1),
        "seniority": round(WEIGHTS["seniority"] * seniority_ratio, 1),
        "location": round(WEIGHTS["location"] * location_ratio, 1),
        "salary": round(WEIGHTS["salary"] * salary_ratio, 1),
        "rights": round(WEIGHTS["rights"] * rights_ratio, 1),
    }
    total = round(sum(components.values()), 1)
    if eligibility["status"] == "fail":
        total = min(total, 45.0)

    band = "strong" if total >= 75 else "possible" if total >= 60 else "skip"

    flags = []
    if eligibility["status"] == "fail":
        flags.append("eligibility: " + "; ".join(eligibility["reasons"]))
    if required_missing:
        flags.append(f"{len(required_missing)} required skill(s) missing")
    if salary_ratio == 0.0:
        flags.append("advertised salary below your target")
    _pr_level = str(profile.get("seniority", "intermediate"))
    _jd_i = SENIORITY_ORDER.index(jd_level) if jd_level in SENIORITY_ORDER else -1
    _pr_i = SENIORITY_ORDER.index(_pr_level) if _pr_level in SENIORITY_ORDER else -1
    if seniority_ratio <= 0.35 or (_jd_i >= 0 and _pr_i >= 0 and _jd_i > _pr_i):
        flags.append(f"seniority mismatch (ad: {jd_level}, you: {profile.get('seniority')})")
    if location_ratio <= 0.3:
        flags.append("location/work-mode mismatch")
    years = extract_years(jd_text)
    if years and profile.get("years_experience") is not None:
        if int(profile["years_experience"]) + 1 < years:
            flags.append(f"ad asks ~{years} years; you list {profile['years_experience']}")

    # Section 2 matching details (honest; no invented evidence/outcomes)
    try:
        import matching as _matching  # type: ignore
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        _matching = __import__("matching")
        per_section = _matching.per_section_skills(profile, jd_text)
        evidence = _matching.evidence_map(matched, profile)
        eligibility_details = _matching.eligibility_details(profile, jd_text)
        seniority_detail = _matching.seniority_years(profile, jd_text, jd_title)
        salary_detail = _matching.salary_range(jd_text + " " + str(jd.get("salary", "")))
        total_rewards = _matching.extract_total_rewards(jd_text)
        title_synonyms = _matching.title_synonyms(jd_title)
        title_family = _matching.title_family(jd_title)
        if enable_semantic:
            semantic = _matching.semantic_match(profile_text, jd_text)
        else:
            semantic = {"available": False, "similarity": None,
                        "note": "Semantic matching disabled; keyword rubric only."}
        if enable_semantic:
            rubric = _matching.scoring_rubric()
        else:
            rubric = {"version": "1.0", "weights": dict(WEIGHTS), "default_weights": dict(WEIGHTS)}
    except Exception:
        per_section = {}
        evidence = []
        eligibility_details = {}
        seniority_detail = {}
        salary_detail = {}
        total_rewards = {}
        title_synonyms = []
        title_family = ""
        semantic = {"available": False, "similarity": None, "note": "matching module unavailable"}
        rubric = {"version": "1.0", "weights": {}}

    # Heuristic scam / fake-posting flags (issue #7). Reasons are shown in the
    # app and CLI; the role is never auto-deleted or hidden.
    try:
        scam_report = _scam_flags.detect_scam_flags(
            jd_text, jd_title, jd.get("company", ""), jd.get("location", ""),
            jd.get("source", ""), salary_info, jd.get("url", "") or jd.get("jd", ""),
        )
    except Exception:
        scam_report = {"flags": [], "reasons": [], "labels": [], "has_flags": False}

    for scam_flag in scam_report["flags"]:
        message = "possible scam: " + scam_flag["reason"]
        if message not in flags:
            flags.append(message)

    return {
        "jd": jd.get("url") or jd.get("file", ""),
        "title": jd_title,
        "company": jd.get("company", ""),
        "fit_score": total,
        "band": band,
        "components": components,
        "matched_skills": matched,
        "missing_skills": missing,
        "required_missing": required_missing,
        "eligibility": eligibility,
        "salary": salary_info,
        "seniority": {"ad": jd_level, "you": profile.get("seniority")},
        "flags": flags,
        "scam_flags": scam_report["flags"],
        "scam_reasons": scam_report["reasons"],
        "summary": _summary(total, band, matched, missing, eligibility),
        # Section 2 additions
        "sections": per_section,
        "evidence": evidence,
        "eligibility_details": eligibility_details,
        "seniority_detail": seniority_detail,
        "salary_detail": salary_detail,
        "total_rewards": total_rewards,
        "title_synonyms": title_synonyms,
        "title_family": title_family,
        "semantic": semantic,
        "rubric": rubric,
    }


def _summary(total, band, matched, missing, eligibility) -> str:
    bits = [f"{total}/100 ({band})."]
    if matched:
        bits.append("Strong on: " + ", ".join(matched[:6]) + ".")
    if missing:
        bits.append("Gaps: " + ", ".join(missing[:6]) + ".")
    if eligibility["status"] == "fail":
        bits.append("Eligibility risk: " + "; ".join(eligibility["reasons"]) + ".")
    return " ".join(bits)


def iter_jds(path: Path):
    if path.is_dir():
        for p in sorted(path.iterdir()):
            if p.suffix in {".json", ".txt"}:
                jd = load_jd(p)
                jd.setdefault("file", str(p))
                yield jd
    else:
        jd = load_jd(path)
        jd.setdefault("file", str(path))
        yield jd


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Score job ads against your profile.")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--jd", required=True, help="a .json/.txt file or a directory")
    ap.add_argument("--out", help="write results to this JSON file")
    ap.add_argument("--min", type=float, default=0, help="only print jobs at or above this score")
    args = ap.parse_args(argv)

    profile = load_profile(args.profile)
    results = []
    for jd in iter_jds(Path(args.jd)):
        result = score_job(profile, jd)
        results.append(result)
        if result["fit_score"] >= args.min:
            print(f"\n{result['fit_score']:>5.1f}  {result['band']:<8}  {result['title'] or '(untitled)'}")
            if result["company"]:
                print(f"        {result['company']}")
            print(f"        {result['summary']}")
            if result["flags"]:
                print("        flags: " + "; ".join(result["flags"]))

    results.sort(key=lambda r: r["fit_score"], reverse=True)
    if args.out:
        # Merge into any existing scores file (keyed by JD URL): a run that
        # only scored a subset (e.g. CI checkout with few JD files on disk)
        # must never shrink scores.json and lose previously scored roles.
        out_path = Path(args.out)
        merged = {}
        if out_path.is_file():
            try:
                existing = json.loads(out_path.read_text(encoding="utf-8"))
                for entry in existing if isinstance(existing, list) else []:
                    if isinstance(entry, dict):
                        key = entry.get("jd") or entry.get("url") or ""
                        if key and key not in merged:
                            merged[key] = entry
            except Exception:
                merged = {}
        for entry in results:
            key = entry.get("jd") or entry.get("url") or ""
            if key:
                # Keep fields the scorer does not produce itself (for example
                # ats_score, which a separate ATS pass adds). Without this a
                # re-scoring run silently drops those values.
                previous = merged.get(key) or {}
                merged[key] = {**previous, **entry}
            else:
                merged[f"__nokey_{len(merged)}"] = entry
        final = sorted(merged.values(), key=lambda r: r.get("fit_score", 0), reverse=True)
        out_path.write_text(json.dumps(final, indent=2), encoding="utf-8")
        print(f"\nWrote {len(results)} result(s) to {args.out} (merged; {len(final)} total)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
