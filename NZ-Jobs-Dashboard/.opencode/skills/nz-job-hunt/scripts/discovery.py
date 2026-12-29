"""Discovery & sourcing add-ons for the NZ job hunt.

Section 1 features:
- Canonical URL + content keying; cross-board dedupe
- Recruiter + employer contact extraction
- Apply-link workflow (paste URL or paste JD; optional PDF text; score + add
  to tracker master + Filtered rebuild)
- Saved searches + matching + alerts (local JSON, no fabricated results)
- Watch-list companies
- Source registry (active / fallback / stub / blocked; honest status)

No external scraping is invented. Active scraping uses existing repo
fetch/score/tracker; stub sources are registered but not claimed to work.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

SEEK_JOB_RE = re.compile(r"/job/(\d+)", re.I)
EMAIL_PAT = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_PAT = re.compile(r"(?:\+64|0)\s*\d[\d\s\-]{6,14}\d", re.I)

RECRUITER_PAT = re.compile(
    r"(?:recruit(?:er|ment)?|talent acquisition|hiring manager|contact)\s*[:\-]?\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)",
    re.I,
)
CONTACT_NAME_PAT = re.compile(
    r"(?:my name is|i am|i'?m)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)",
    re.I,
)
RECRUITER_NAME_PAT = re.compile(
    r"(?:recruiter|consultant|talent)\s*[:\-]\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)",
    re.I,
)

RECRUITER_COMPANY_PAT = re.compile(
    r"recruit|staffing|personnel|talent|hr\b|people\b|search\b|randstad|hays|"
    r"robert\s*half|robertwalters|manpower|chandler|rabbitt|propeller|hire leaders|gibson|walters",
    re.I,
)

SOURCE_REGISTRY = {
    "seek": {
        "label": "SEEK NZ", "url": "https://www.seek.co.nz", "status": "blocked",
        "type": "scraper",
        "notes": "Search API returns HTTP 403 (verified in Dec 2026 sync runs); "
                 "the headless-browser fallback runs in the local daily runner, "
                 "not repo CI. Use apply-link intake for SEEK listings.",
    },
    "trademe": {
        "label": "Trade Me Jobs", "url": "https://www.trademe.co.nz/jobs", "status": "active",
        "type": "browser", "notes": "Playwright rendered listings",
    },
    "linkedin": {
        "label": "LinkedIn NZ", "url": "https://www.linkedin.com/jobs/search/?location=New%20Zealand",
        "status": "active", "type": "browser", "notes": "Playwright rendered listings; check robots + rate limits in your own use",
    },
    "govt": {
        "label": "NZ Government Jobs", "url": "https://jobs.govt.nz", "status": "active",
        "type": "browser",
        "notes": "Verified Dec 2026: returns rows (5 in the latest dashboard gold). "
                 "Playwright rendered listings; pages up to 8, 45-day window; AJAX",
    },
    "indeed": {
        "label": "Indeed NZ", "url": "https://www.indeed.co.nz", "status": "blocked",
        "type": "stub", "notes": "Cloudflare interstitial / HTTP 403 in headless tests; apply-link workflow instead",
    },
    "wowjobs": {
        "label": "WowJobs NZ", "url": "https://www.wowjobs.co.nz", "status": "stub",
        "type": "stub", "notes": "Registered; scraper not implemented; paste URL / JD via apply-link",
    },
    "jora": {
        "label": "Jora NZ", "url": "https://nz.jora.com", "status": "stub",
        "type": "stub", "notes": "Registered; scraper not implemented; paste URL / JD via apply-link",
    },
    "hays": {
        "label": "Hays NZ", "url": "https://www.hays.net.nz", "status": "stub",
        "type": "stub", "notes": "Registered; scraper not implemented; paste URL / JD via apply-link",
    },
    "robert_half": {
        "label": "Robert Half NZ", "url": "https://www.roberthalf.co.nz", "status": "stub",
        "type": "stub", "notes": "Registered; scraper not implemented; paste URL / JD via apply-link",
    },
    "randstad": {
        "label": "Randstad NZ", "url": "https://www.randstad.co.nz", "status": "stub",
        "type": "stub", "notes": "Registered; scraper not implemented; paste URL / JD via apply-link",
    },
    "si_news": {
        "label": "SI News Jobs", "url": "https://www.sinews.co.nz", "status": "stub",
        "type": "stub", "notes": "Registered; scraper not implemented; paste URL / JD via apply-link",
    },
    "company_careers": {
        "label": "Company career pages", "url": "", "status": "stub",
        "type": "stub", "notes": "Per-company watchlist + apply-link; no universal scraper",
    },
    "hf": {
        "label": "OpenJobData mirror", "url": "", "status": "fallback",
        "type": "mirror", "notes": "Hugging Face mirror; staleness guard >3 days; SEEK-focused",
    },
}


def canonical_url(url) -> str:
    s = str(url or "").strip()
    if not s:
        return ""
    s = s.split("?")[0].split("#")[0].rstrip("/").lower()
    s = re.sub(r"^http://", "https://", s)
    s = re.sub(r"^https://www\.", "https://", s)
    s = s.replace("nz.seek.com", "www.seek.co.nz")
    return s


def canonical_key(url) -> str:
    s = canonical_url(url)
    m = SEEK_JOB_RE.search(s)
    return m.group(1) if m else s


def _norm_text(x) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(x or "").lower()).strip()


def content_key(title, company="", location="") -> str:
    return "|".join([_norm_text(title), _norm_text(company), _norm_text(location)])


def role_key(title, company="") -> str:
    return "|".join([_norm_text(title), _norm_text(company)])


def dedupe_jobs(
    df: pd.DataFrame,
    url_col: str = "Application Link",
    title_col: str = "Job Title",
    company_col: str = "Company",
    location_col: str | None = None,
    source_col: str = "Source",
) -> pd.DataFrame:
    """Dedupe jobs across boards by canonical URL + content + role key.
    Keeps first occurrence; adds `Duplicate Sources` combining sources for
    rows that had duplicates on other boards; `Duplicate Count`.
    """
    if df is None or df.empty:
        return df

    work = df.copy()
    work["_canonical_key"] = work.get(url_col, "").astype(str).map(canonical_key) if url_col in work else ""
    titles = work.get(title_col, pd.Series(dtype="object")).astype(str)
    companies = work.get(company_col, pd.Series(dtype="object")).astype(str)
    if location_col and location_col in work:
        locations = work[location_col].astype(str)
    else:
        locations = pd.Series([""] * len(work))
    work["_content_key"] = [content_key(t, c, l) for t, c, l in zip(titles, companies, locations)]
    work["_role_key"] = [role_key(t, c) for t, c in zip(titles, companies)]

    seen_urls: set = set()
    seen_content: set = set()
    seen_role: dict = {}
    keep_idx = []
    duplicate_sources: dict = {}

    def _add_dup(keep_key, source_val):
        duplicate_sources.setdefault(keep_key, set())
        if source_val:
            duplicate_sources[keep_key].add(str(source_val).strip())

    for idx, row in work.iterrows():
        src = str(row.get(source_col, "") or "").strip() if source_col in work else ""
        url_key = row["_canonical_key"]
        cont_key = row["_content_key"]
        rkey = row["_role_key"]

        existing_key = None
        if url_key and url_key in seen_urls:
            existing_key = url_key
        elif cont_key and cont_key != "||" and cont_key in seen_content:
            existing_key = cont_key
        elif rkey and rkey != "|" and rkey in seen_role:
            existing_key = seen_role[rkey]

        if existing_key is not None:
            anchor = seen_role.get(rkey, keep_idx[-1] if keep_idx else idx) if rkey else (keep_idx[-1] if keep_idx else idx)
            _add_dup(anchor, src)
            continue

        keep_idx.append(idx)
        if url_key:
            seen_urls.add(url_key)
        if cont_key:
            seen_content.add(cont_key)
        if rkey:
            seen_role[rkey] = idx
        duplicate_sources[idx] = {src} if src else set()

    result = work.loc[keep_idx].copy()
    result["Duplicate Count"] = result.index.map(lambda i: max(0, len(duplicate_sources.get(i, set())) - 1 + (1 if duplicate_sources.get(i) else 0)) )
    result["Duplicate Sources"] = result.index.map(lambda i: ", ".join(sorted(duplicate_sources.get(i, set()))) )
    result = result.drop(columns=["_canonical_key", "_content_key", "_role_key"], errors="ignore")
    result.reset_index(drop=True, inplace=True)
    return result


def extract_recruiter_info(text, company="") -> dict:
    """Best-effort recruiter + employer contact extraction (no invention)."""
    t = text or ""
    email = EMAIL_PAT.search(t)
    phone = PHONE_PAT.search(t)
    recruiter_name = None
    for pat in (RECRUITER_NAME_PAT, RECRUITER_PAT, CONTACT_NAME_PAT):
        m = pat.search(t)
        if m:
            recruiter_name = m.group(1).strip()
            break

    recruiter_flag = recruiter_posted(company, t)
    return {
        "recruiter_name": recruiter_name or "",
        "contact_email": email.group(0) if email else "",
        "contact_phone": phone.group(0).strip() if phone else "",
        "recruiter_posted": bool(recruiter_flag),
        "poster_type": "recruiter" if recruiter_flag else "employer",
        "company": str(company or "").strip(),
    }


def recruiter_posted(company="", text="") -> bool:
    """Heuristic: recruiter/staffing/HR agency vs direct employer."""
    if RECRUITER_COMPANY_PAT.search(str(company or "")):
        return True
    if re.search(r"on behalf of|recruiting on behalf|we are recruiting on behalf", text or "", re.I):
        return True
    return False


def _scores_module():
    try:
        from score import score_job, load_profile  # type: ignore
    except Exception:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from score import score_job, load_profile  # type: ignore
    return score_job, load_profile


def apply_link(
    workspace: str | Path,
    url: str = "",
    jd_text: str = "",
    title: str = "",
    company: str = "",
    location: str = "",
    source: str = "paste",
    min_fit: float = 0.0,
    profile_path: str | Path | None = None,
    fetch_rendered: bool = False,
) -> dict:
    """Apply-link workflow: paste URL or paste JD; score; add to tracker master.
    Rebuilds Filtered + group sheets. Returns scoring + add result (honest
    errors; no fabricated scores)."""
    workspace = Path(workspace)
    if not jd_text and url and fetch_rendered:
        try:
            fetch_jd = Path(__file__).resolve().parent / "fetch_jd.py"
            out_dir = workspace / "jds"
            out_dir.mkdir(parents=True, exist_ok=True)
            result = subprocess.run(
                [sys.executable, str(fetch_jd), "--out-dir", str(out_dir), "--url", url],
                capture_output=True, text=True, timeout=90,
            )
            # read newly saved .txt matching URL key
            key = canonical_key(url)
            for p in sorted(out_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:5]:
                try:
                    data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    continue
                if canonical_key(data.get("url", "")) == key:
                    jd_text = data.get("text", "") or ""
                    title = title or data.get("title", "") or ""
                    company = company or data.get("company", "") or ""
                    location = location or data.get("location", "") or ""
                    break
            if not jd_text and result.stdout:
                m = re.search(r"ok: \d+ chars -> (.+)\n", result.stdout)
                if m:
                    txt_path = out_dir / m.group(1).strip()
                    if txt_path.exists():
                        jd_text = txt_path.read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            return {"ok": False, "error": f"fetch failed: {exc}"}

    if not jd_text.strip():
        return {"ok": False, "error": "no job description provided (paste JD or fetch URL)"}

    score_job, load_profile = _scores_module()

    if profile_path is None:
        # try common locations
        for cand in [Path("profile.json"), Path("NZ-Jobs-Dashboard/nz-job-hunt/profile.json"), workspace.parent.parent.parent / "profile.json"]:
            if Path(cand).exists():
                profile_path = cand
                break
        if profile_path is None:
            return {"ok": False, "error": "profile.json not found"}

    try:
        profile = load_profile(profile_path)
    except Exception as exc:
        return {"ok": False, "error": f"profile load failed: {exc}"}

    jd = {
        "url": url or f"pasted://{abs(hash(jd_text[:200]))}",
        "jd": url or f"pasted://{abs(hash(jd_text[:200]))}",
        "title": title or _guess_title(jd_text),
        "company": company,
        "location": location,
        "text": jd_text,
        "source": source,
    }

    result = score_job(profile, jd)
    fit = float(result.get("fit_score", 0) or 0)

    recommended = result.get("band", "")

    # Heuristic scam / fake-posting flags (issue #7) + repost check across
    # captured JDs already in this workspace. Flags are informational only:
    # the role is still added to the tracker unless the user chooses otherwise.
    scam_mod = None
    all_scam_flags: list[dict] = []
    try:
        import scam_flags as scam_mod  # type: ignore
        all_scam_flags = list(result.get("scam_flags", []) or [])
        jds_dir = workspace / "jds"
        entries = []
        if jds_dir.is_dir():
            for p in sorted(jds_dir.glob("*.json")):
                try:
                    data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    continue
                entries.append({
                    "key": canonical_key(data.get("url", "")) or p.stem,
                    "company": data.get("company", ""),
                    "text": data.get("text", ""),
                })
        new_key = canonical_key(url) or ("pasted-" + __import__("hashlib").sha1(jd_text.encode("utf-8", errors="ignore")).hexdigest()[:12])
        entries.append({"key": new_key, "company": company or result.get("company", ""), "text": jd_text})
        repost_map = scam_mod.detect_repost_flags(entries)
        repost = repost_map.get(new_key, [])
        if repost:
            all_scam_flags = scam_mod.merge_repost_flags(all_scam_flags, repost)
            for f in repost:
                msg = "possible scam: " + f["reason"]
                if msg not in result.setdefault("flags", []):
                    result["flags"].append(msg)
        result["scam_flags"] = all_scam_flags
        if scam_mod is not None:
            result["scam_reasons"] = [f.get("reason", "") for f in all_scam_flags]
        # Persist the captured/pasted JD locally (workspace/jds/ is gitignored)
        # so tracker enrichment, dedupe and repost checks can reuse it.
        try:
            jds_dir.mkdir(parents=True, exist_ok=True)
            jd_record = {
                "url": url or jd["url"],
                "title": jd.get("title", ""),
                "company": company or result.get("company", ""),
                "location": location,
                "source": source,
                "text": jd_text,
            }
            (jds_dir / f"{new_key}.json").write_text(json.dumps(jd_record, indent=2), encoding="utf-8")
        except Exception:
            pass
    except Exception:
        result["scam_flags"] = all_scam_flags
        result["scam_reasons"] = [f.get("reason", "") for f in all_scam_flags]

    row = {
        "company": result.get("company", "") or company,
        "role": result.get("title", "") or title or jd["title"],
        "location": location,
        "fit": result.get("fit_score", ""),
        "ats": result.get("ats_score", "") or result.get("fit_score", ""),
        "url": url or jd["url"],
        "notes": result.get("summary", ""),
        "status": "Shortlisted",
        "source": source,
        "date_posted": "",
        "date_closing": "",
    }

    add_ok = False
    add_error = ""
    if fit >= min_fit:
        try:
            tracker_mod = __import__("tracker")
            add_ok = bool(tracker_mod.add_row(workspace, "Shortlist", row))
            if add_ok:
                pass
        except Exception as exc:
            add_error = str(exc)

    return {
        "ok": True,
        "added": add_ok,
        "add_error": add_error,
        "scoring": result,
        "recruiter": extract_recruiter_info(jd_text, result.get("company", "") or company),
        "recommended_fit": recommended,
        "url": url,
    }


def _guess_title(text) -> str:
    for line in (text or "").split("\n"):
        s = line.strip()
        if s and len(s) < 120:
            return s[:120]
    return ""


def _saved_path(workspace, name) -> Path:
    ws = Path(workspace)
    p = ws / name
    return p


def load_saved_searches(workspace: str | Path) -> list[dict]:
    p = _saved_path(workspace, "saved_searches.json")
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def add_saved_search(
    workspace: str | Path,
    name: str,
    query: str = "",
    keywords: list[str] | None = None,
    locations: list[str] | None = None,
    sources: list[str] | None = None,
    min_match: float = 60,
    min_ats: float = 70,
    remote_only: bool = False,
    closing_within_days: int | None = None,
) -> dict:
    p = _saved_path(workspace, "saved_searches.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    searches = load_saved_searches(workspace)
    entry = {
        "id": (name or query or "search").lower().replace(" ", "-")[:50] or "search",
        "name": name or query or "Saved search",
        "query": query,
        "keywords": keywords or [],
        "locations": locations or [],
        "sources": sources or [],
        "min_match": min_match,
        "min_ats": min_ats,
        "remote_only": remote_only,
        "closing_within_days": closing_within_days,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    searches = [s for s in searches if s.get("id") != entry["id"]]
    searches.append(entry)
    p.write_text(json.dumps(searches, indent=2), encoding="utf-8")
    return entry


def _row_matches_search(row, search) -> bool:
    title = str(row.get("Job Title", "") or "").lower()
    company = str(row.get("Company", "") or "").lower()
    location = str(row.get("Location", "") or "").lower()
    notes = str(row.get("Notes", "") or "").lower()
    source = str(row.get("Source", "") or "").lower()
    blob = " ".join([title, company, location, notes, source])

    query = (search.get("query") or "").lower()
    if query and query not in blob:
        return False

    keywords = [k.lower() for k in (search.get("keywords") or []) if k]
    if keywords and not any(k in blob for k in keywords):
        return False

    locations = [l.lower() for l in (search.get("locations") or []) if l]
    if locations and not any(l in location for l in locations):
        return False

    sources = [s.lower() for s in (search.get("sources") or []) if s]
    if sources and source not in sources:
        return False

    min_match = float(search.get("min_match", 0) or 0)
    match_val = pd.to_numeric(row.get("Match Score", 0), errors="coerce") or 0
    if match_val < min_match:
        return False

    min_ats = float(search.get("min_ats", 0) or 0)
    ats_val = pd.to_numeric(row.get("ATS Score", 0), errors="coerce") or 0
    if ats_val < min_ats:
        return False

    if search.get("remote_only"):
        wm = (str(row.get("Work Mode", "") or "") + " " + location).lower()
        if not re.search(r"remote|hybrid|work from home|wfh", wm):
            return False

    closing_days = search.get("closing_within_days")
    if closing_days:
        dc = pd.to_datetime(row.get("Date Closing", ""), errors="coerce")
        if pd.isna(dc):
            return False
        today = pd.Timestamp.today().normalize()
        if not (today <= dc <= today + pd.Timedelta(days=int(closing_days))):
            return False

    return True


def check_saved_searches(workspace: str | Path, df: pd.DataFrame) -> list[dict]:
    """Return per-search matching rows (real matching only; no synthetic results)."""
    if df is None or df.empty:
        return [{"search": s, "matches": []} for s in load_saved_searches(workspace)]
    searches = load_saved_searches(workspace)
    out = []
    for s in searches:
        matching = [row for _, row in df.iterrows() if _row_matches_search(row, s)]
        out.append({"search": s, "matches": matching, "count": len(matching)})
    return out


# Known NZ employer name variants that refer to the same company. Entries
# are normalised through normalize_company() before comparison, so
# punctuation/casing/suffix differences do not matter -- but tokens must
# match exactly (never substring): "EY" must not match "Worley" or
# "Beyond Recruitment" (Muse #18 false positives).
COMPANY_ALIAS_GROUPS = [
    {"one nz", "one new zealand", "vodafone nz", "vodafone new zealand"},
    {"ey", "ey new zealand", "ey nz", "ey oceania", "ernst and young", "ernst & young"},
    {"anz", "anz bank", "anz new zealand", "anz bank new zealand", "australia and new zealand banking group"},
    {"spark", "spark nz", "spark new zealand"},
    {"ird", "inland revenue", "inland revenue department"},
    {"stats nz", "statistics new zealand"},
]

_LEGAL_SUFFIX_TOKENS = {"ltd", "limited", "inc", "llc", "pty", "co", "corp", "corporation", "company"}


def normalize_company(name) -> str:
    """Normalise a company name for comparison: lowercase, punctuation to
    spaces, whitespace collapsed, trailing legal-suffix tokens dropped
    ('Acme Ltd' -> 'acme'). Empty when nothing usable remains."""
    tokens = re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).split()
    while tokens and tokens[-1] in _LEGAL_SUFFIX_TOKENS:
        tokens.pop()
    return " ".join(tokens)


def company_matches(entry, company) -> bool:
    """True when a watch-list entry and a listing company are the same
    employer under exact normalised-token matching or a known alias group.
    Substring matches never count."""
    wanted = normalize_company(entry)
    actual = normalize_company(company)
    if not wanted or not actual:
        return False
    if wanted == actual or sorted(wanted.split()) == sorted(actual.split()):
        return True
    for group in COMPANY_ALIAS_GROUPS:
        normalised = {normalize_company(member) for member in group}
        if wanted in normalised and actual in normalised:
            return True
    return False


def load_watchlist(workspace: str | Path) -> list[str]:
    p = _saved_path(workspace, "watchlist.json")
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        if isinstance(data, list):
            return [str(x).strip() for x in data if str(x).strip()]
        if isinstance(data, dict):
            return [str(x).strip() for x in (data.get("companies") or []) if str(x).strip()]
    except Exception:
        pass
    return []


def add_watchlist_company(workspace: str | Path, company: str) -> list[str]:
    p = _saved_path(workspace, "watchlist.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    companies = load_watchlist(workspace)
    company = (company or "").strip()
    if company and not any(company_matches(company, existing) for existing in companies):
        companies.append(company)
    p.write_text(json.dumps({"companies": companies}, indent=2), encoding="utf-8")
    return companies


def check_watchlist(workspace: str | Path, df: pd.DataFrame) -> list[dict]:
    companies = load_watchlist(workspace)
    if not companies or df is None or df.empty:
        return [{"company": c, "matches": [], "count": 0} for c in companies]
    out = []
    company_col = df.get("Company", pd.Series(dtype="object")).astype(str)
    for c in companies:
        matching = [row for _, row in df[company_col.map(lambda v, entry=c: company_matches(entry, v))].iterrows()]
        out.append({"company": c, "matches": matching, "count": len(matching)})
    return out


def source_registry() -> dict:
    return dict(SOURCE_REGISTRY)


def render_source_registry():
    return [
        {"Source": v["label"], "Status": v["status"], "Type": v["type"], "URL": v.get("url", ""), "Notes": v.get("notes", "")}
        for v in SOURCE_REGISTRY.values()
    ]
