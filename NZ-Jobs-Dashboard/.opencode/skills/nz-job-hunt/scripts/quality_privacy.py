"""Quality, privacy, reliability (Section 7).

Tests:
- run_selftest; unit + integration + e2e scaffolding; scoring tests;
  tracker rebuild tests; rendering + filter checks; schema validation;
  test fixtures separate from personal data

Scraper resilience:
- retry_call + http_get_with_retry retries + exponential backoff + jitter;
  rate limiter; stale cache guard; source health checks; rendered + API
  fallbacks; screenshot on failure; canary checks; honest error + no
  fabricated content

Privacy:
- scan_pii + scan_repo_pii; scan_secrets; list committed sensitive
  artifacts; no secrets printed; data retention + export + delete;
  local-first checklist; no personal CVs committed; `Master CVs/`
  gitignored verification

Repo hygiene:
- LFS for tracker binaries if shared; branch protection checklist;
  pre-commit checklist; `.env.example`; runbook; `.gitignore` checks
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# ---------- retry + rate limiting + backoff ----------

def retry_call(fn, retries=3, backoff_base=1.5, jitter=0.2, sleep=True, on_error=None):
    """Retry with exponential backoff + jitter. Returns fn result or raises
    last exception; returns honest error dict if `on_error` callable given."""
    last_exc = None
    for attempt in range(1, max(1, retries) + 1):
        try:
            return fn(attempt)
        except Exception as e:
            last_exc = e
            if on_error:
                on_error(e, attempt)
            if attempt < retries and sleep:
                delay = backoff_base ** (attempt - 1) + random.uniform(0, jitter)
                time.sleep(delay)
    if on_error:
        return on_error(last_exc, retries, final=True)
    raise last_exc  # type: ignore


class RateLimiter:
    def __init__(self, min_interval_seconds=1.0):
        self.min_interval = min_interval_seconds
        self._last = 0.0

    def wait(self):
        now = time.monotonic()
        elapsed = now - self._last
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last = time.monotonic()


def http_get_with_retry(url, retries=3, timeout=15, headers=None, backoff_base=1.5, rate_limiter: RateLimiter | None = None) -> dict:
    """Retry + backoff + rate limiting; returns honest status + body or
    error; no fabricated content; no secrets logged."""
    hdrs = {"User-Agent": "nz-job-hunt-toolkit/1.0", **(headers or {})}

    def _attempt(_n):
        if rate_limiter:
            rate_limiter.wait()
        req = urllib.request.Request(url, headers=hdrs, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return {"ok": True, "status": resp.status, "body": body, "url": url}

    def _on_err(exc, attempt, final=False):
        status = None
        if isinstance(exc, urllib.error.HTTPError):
            status = exc.code
            # don't retry on 4xx client errors except 429
            if status and 400 <= status < 500 and status != 429:
                return {"ok": False, "status": status, "error": str(exc)[:300], "url": url, "attempts": attempt, "no_retry": True}
        return {"ok": False, "status": status, "error": str(exc)[:300], "url": url, "attempts": attempt, "final": final}

    result = retry_call(_attempt, retries=retries, backoff_base=backoff_base, on_error=_on_err, sleep=True)
    return result


def stale_cache_guard(path, max_age_days=3) -> dict:
    """Check cache freshness; honestly returns stale + age + whether to
    re-fetch; mtime-based."""
    p = Path(path)
    if not p.exists():
        return {"exists": False, "stale": True, "note": "no cache; fetch needed"}
    try:
        mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)
        age_days = (datetime.now(timezone.utc) - mtime).total_seconds() / 86400
    except Exception:
        return {"exists": True, "stale": True, "note": "could not read mtime"}
    stale = age_days > max_age_days
    return {
        "exists": True, "stale": stale, "age_days": round(age_days, 2),
        "max_age_days": max_age_days, "mtime_utc": mtime.isoformat(),
        "note": "re-fetch" if stale else "fresh",
    }


def source_health_checks(sources: dict, canary: bool = False, workspace=None) -> list[dict]:
    """Check which source adapters are importable + canary URL reachable.
    Honest per-source status; no scraping performed by check itself."""
    results = []
    for name, meta in (sources or {}).items():
        entry = {"source": name, "label": (meta or {}).get("label", name), "adapter_status": (meta or {}).get("status", "unknown")}
        # adapter importability
        try:
            if name == "seek":
                import browser_sources  # noqa
                entry["adapter_importable"] = True
            elif name in ("trademe", "govt", "linkedin"):
                import browser_sources  # noqa
                entry["adapter_importable"] = hasattr(browser_sources, f"fetch_{name}_dataframe")
            else:
                entry["adapter_importable"] = None
        except Exception as e:
            entry["adapter_importable"] = False; entry["import_error"] = str(e)[:150]

        # canary URL check
        if canary and (meta or {}).get("url"):
            canary_result = http_get_with_retry(meta["url"], retries=1, timeout=10)
            entry["canary_reachable"] = canary_result.get("ok", False)
            entry["canary_status"] = canary_result.get("status")
            entry["canary_error"] = (canary_result.get("error","") or "")[:150] if not canary_result.get("ok") else ""
        results.append(entry)
    return results


def rendered_with_api_fallback(url, rendered_fn=None, api_fn=None, rendered_kwargs=None, api_kwargs=None) -> dict:
    """Try rendered (Playwright) first, then API fallback; honest which
    succeeded; no fabricated content."""
    rendered_kwargs = rendered_kwargs or {}; api_kwargs = api_kwargs or {}
    if rendered_fn:
        try:
            data = rendered_fn(url, **rendered_kwargs)
            if data: return {"ok": True, "mode": "rendered", "data": data}
        except Exception as e:
            rendered_error = str(e)[:300]
        else:
            rendered_error = "rendered returned empty"
    else:
        rendered_error = "no rendered fn"

    if api_fn:
        try:
            data = api_fn(url, **api_kwargs)
            if data: return {"ok": True, "mode": "api", "data": data, "rendered_error": rendered_error}
        except Exception as e:
            return {"ok": False, "mode": "failed", "rendered_error": rendered_error, "api_error": str(e)[:300]}
    return {"ok": False, "mode": "failed", "rendered_error": rendered_error}


def screenshot_on_failure(url, out_path, timeout=30000) -> dict:
    """Render screenshot of a failed page via Playwright; honest if
    unavailable; no fabricated screenshots."""
    out = Path(out_path); out.parent.mkdir(parents=True, exist_ok=True)
    pwlibs = Path.home() / "venvs" / "pwlibs"
    if pwlibs.is_dir():
        existing = os.environ.get("LD_LIBRARY_PATH", "")
        if str(pwlibs) not in existing.split(":"):
            os.environ["LD_LIBRARY_PATH"] = f"{pwlibs}:{existing}" if existing else str(pwlibs)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1400, "height": 1000})
            page.goto(url, wait_until="networkidle", timeout=timeout)
            page.screenshot(path=str(out), full_page=True)
            browser.close()
        return {"ok": True, "screenshot": str(out)}
    except Exception as e:
        return {"ok": False, "error": str(e)[:300], "note": "screenshot unavailable; no fabricated image"}


def canary_check(url_or_fn, canary_url=None, canary_marker=None) -> dict:
    """Simple canary: request known URL + check marker present; honest."""
    if callable(url_or_fn):
        try:
            result = url_or_fn()
            return {"ok": bool(result), "mode": "fn"}
        except Exception as e:
            return {"ok": False, "mode": "fn", "error": str(e)[:200]}
    url = canary_url or url_or_fn
    resp = http_get_with_retry(url, retries=1, timeout=15)
    if not resp.get("ok"):
        return {"ok": False, "status": resp.get("status"), "error": resp.get("error","")[:200], "url": url}
    body = resp.get("body", b"")
    text = body.decode("utf-8", errors="ignore") if isinstance(body, bytes) else str(body)
    marker_ok = canary_marker.lower() in text.lower() if canary_marker else len(text) > 100
    return {"ok": marker_ok, "status": resp.get("status"), "marker_checked": bool(canary_marker), "marker_found": marker_ok, "url": url}


# ---------- Schema validation ----------

TRACKER_REQUIRED_COLUMNS = [
    "Date", "Company", "Job Title", "Source", "Job URL", "Location", "Work Mode",
    "Match Score", "Resume Used", "Cover Letter", "Status", "Notes", "ATS Score",
    "Date Posted", "Date Closing",
]

TRACKER_GROUP_SHEETS = ["Submitted", "Needs User Input", "Ready (Not Submitted)", "Skipped", "Interviews & Outcomes"]

SCORE_REQUIRED_KEYS = [
    "jd", "title", "company", "fit_score", "band", "components", "matched_skills",
    "missing_skills", "required_missing", "eligibility", "salary", "seniority", "flags", "summary",
    # Section 2 additions
    "sections", "evidence", "eligibility_details", "seniority_detail", "salary_detail",
    "total_rewards", "title_synonyms", "title_family", "semantic", "rubric",
]

SCORE_COMPONENTS_REQUIRED = ["skills", "title", "seniority", "location", "salary", "rights"]


def validate_tracker_schema(workspace) -> dict:
    """Validate tracker structure + sheets + columns + types + preserved
    fields; honest findings."""
    try:
        from openpyxl import load_workbook
    except ImportError:
        return {"ok": False, "error": "openpyxl missing"}
    tracker = Path(workspace) / "applications.xlsx"
    if not tracker.exists():
        return {"ok": False, "error": f"tracker not found {tracker}"}
    wb = load_workbook(tracker)
    issues = []

    for sheet in ["Applications", "Filtered", "Summary"] + TRACKER_GROUP_SHEETS:
        if sheet not in wb.sheetnames:
            issues.append(f"missing sheet: {sheet}")

    if "Applications" in wb.sheetnames:
        ws = wb["Applications"]
        headers = [c.value for c in ws[1] if c.value]
        for req in TRACKER_REQUIRED_COLUMNS:
            if req not in headers:
                issues.append(f"missing column: {req}")
        # numeric check sample
        match_idx = headers.index("Match Score") + 1 if "Match Score" in headers else None
        ats_idx = headers.index("ATS Score") + 1 if "ATS Score" in headers else None
        for r in range(2, min(ws.max_row, 50) + 1):
            if match_idx:
                v = ws.cell(r, match_idx).value
                if v not in (None, "") and not _is_num(v): issues.append(f"row {r}: Match Score not numeric {v!r}")
            if ats_idx:
                v = ws.cell(r, ats_idx).value
                if v not in (None, "") and not _is_num(v): issues.append(f"row {r}: ATS Score not numeric {v!r}")
    # Filtered carries columns
    if "Filtered" in wb.sheetnames:
        fs = wb["Filtered"]; fheaders = [c.value for c in fs[1] if c.value]
        for req in TRACKER_REQUIRED_COLUMNS:
            if req not in fheaders:
                issues.append(f"Filtered missing column: {req}")
    return {"ok": not issues, "issues": issues[:50], "n_issues": len(issues), "sheets": wb.sheetnames}


def _is_num(v):
    try: float(v); return True
    except Exception: return False


def validate_score_schema(score_item: dict) -> dict:
    issues = [k for k in SCORE_REQUIRED_KEYS if k not in score_item]
    components = score_item.get("components", {}) or {}
    missing_components = [k for k in SCORE_COMPONENTS_REQUIRED if k not in components]
    # range checks
    fit = score_item.get("fit_score")
    if isinstance(fit, (int, float)) and not (0 <= fit <= 100): issues.append("fit_score out of 0-100")
    return {"ok": not issues and not missing_components, "missing_keys": issues, "missing_components": missing_components}


def validate_scores_json(workspace) -> dict:
    p = Path(workspace) / "scores.json"
    if not p.exists(): return {"ok": False, "error": "scores.json not found"}
    try: data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
    except Exception as e: return {"ok": False, "error": str(e)[:200]}
    if isinstance(data, dict): data = list(data.values())
    if not isinstance(data, list): return {"ok": False, "error": "scores.json not a list"}
    problems = []
    for i, item in enumerate(data[:100]):
        v = validate_score_schema(item)
        if not v["ok"]: problems.append({"index": i, **v})
    return {"ok": not problems, "n": len(data), "sampled": min(100, len(data)), "problems": problems[:20]}


# ---------- Privacy + PII + secrets scan ----------

PII_PATTERNS = {
    "email": re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
    "phone_nz": re.compile(r"(?:\+64|0)\s*\d[\d\s\-]{6,14}\d"),
    "nz_ird": re.compile(r"\b\d{2,3}[-\s]?\d{3}[-\s]?\d{3}\b"),  # NZ IRD rough
    "nz_drivers_licence": re.compile(r"\b[A-Z]{3}\d{3}[-\s]?\d{3}[-\s]?\d{2,3}[-\s]?[A-Z]\d{2}\b"),
    "passport": re.compile(r"\b[A-Z]{1,2}\d{6,8}\b"),
}

SECRET_PATTERNS = {
    "slack_token": re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    "slack_webhook": re.compile(r"https://hooks\.slack\.com/services/[A-Za-z0-9/]+"),
    "github_token": re.compile(r"ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"),
    "google_api_key": re.compile(r"AIza[0-9A-Za-z\-_]{30,}"),
    "openai_key": re.compile(r"sk-[A-Za-z0-9]{20,}"),
    "aws_access_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "generic_secret": re.compile(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,}['\"]?"),
}

SENSITIVE_FILES = [
    ".env", "secrets.toml", ".streamlit/secrets.toml", "credentials.json", "token.json",
    "Master CVs", "Master CVs", "applications.xlsx", "applications.xls", "profile.json",
]


def scan_pii(text, include_kinds=None) -> list[dict]:
    """Scan text for PII patterns; returns kind + match preview (masked);
    no full secret output; honest findings."""
    findings = []
    kinds = include_kinds or list(PII_PATTERNS.keys())
    for kind in kinds:
        pat = PII_PATTERNS.get(kind)
        if not pat: continue
        for m in pat.finditer(text or ""):
            raw = m.group(0)
            masked = raw[:3] + "***" + raw[-3:] if len(raw) > 8 else "***"
            findings.append({"kind": kind, "match_masked": masked, "position": m.start()})
    return findings


def scan_secrets(text) -> list[dict]:
    findings = []
    for kind, pat in SECRET_PATTERNS.items():
        for m in pat.finditer(text or ""):
            findings.append({"kind": kind, "match_masked": "***redacted***", "position": m.start()})
    return findings


def _git_ls_files(repo_root) -> list[str]:
    try:
        result = subprocess.run(["git", "ls-files"], cwd=str(repo_root), capture_output=True, text=True, timeout=15)
        return [l.strip() for l in result.stdout.split("\n") if l.strip()]
    except Exception:
        return []


def scan_repo_pii(repo_root, scan_contents=False, max_files=200, max_file_size=500_000) -> dict:
    """Scan repo for PII + secrets + committed sensitive artifacts.
    Honestly returns findings; masked; no secrets printed; doesn't delete
    or modify; no external sending."""
    repo = Path(repo_root)
    tracked = _git_ls_files(repo)
    findings = []

    # committed sensitive artifacts
    for path in tracked:
        name = path
        for sens in ["Master CVs", "Master CVs", ".env", "secrets.toml"]:
            if sens in name: findings.append({"type": "committed_sensitive_artifact", "path": name, "what": sens})
        # personal CVs committed check
        if name.lower().endswith((".docx", ".doc", ".pdf")) and ("cv" in name.lower() or "resume" in name.lower()):
            findings.append({"type": "personal_cv_possibly_committed", "path": name})
        if name.lower().endswith(".docx") and ("Master CVs" in name or "Master CVs" in name):
            findings.append({"type": "master_cv_committed", "path": name})

    if scan_contents:
        scanned = 0
        for path in tracked:
            if scanned >= max_files: break
            full = repo / path
            if not full.exists() or not full.is_file(): continue
            if full.suffix.lower() in {".png",".jpg",".jpeg",".gif",".pdf",".docx",".xlsx",".xls",".parquet",".pbix",".zip",".pickle",".pyc"}: continue
            try:
                if full.stat().st_size > max_file_size: continue
                text = full.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            scanned += 1
            pii = scan_pii(text); secrets = scan_secrets(text)
            if pii: findings.append({"type": "pii", "path": path, "findings": pii[:10], "count": len(pii)})
            if secrets: findings.append({"type": "secret", "path": path, "findings": secrets[:10], "count": len(secrets)})

    return {"repo": str(repo), "tracked_files": len(tracked), "findings": findings[:100], "n_findings": len(findings), "note": "Honest scan; findings masked; no secrets printed; no modification; review + remediate (remove from git + history if needed); no external sending."}


def verify_gitignore(workspace_repo_root, required_patterns=None) -> dict:
    repo = Path(workspace_repo_root)
    patterns = required_patterns or ["Master CVs/", "*.env", ".env", ".streamlit/secrets.toml", "CV and Cover letter/", "tailored_cvs/", "cv_versions.json", "letter_versions.json", "*.log"]
    root_ignore = ""
    for cand in [repo / ".gitignore", repo / "NZ-Jobs-Dashboard" / ".gitignore", repo / "NZ-Jobs-Dashboard" / "nz-job-hunt" / ".gitignore"]:
        if cand.exists(): root_ignore += "\n" + cand.read_text(encoding="utf-8", errors="ignore")
    missing = []
    for p in patterns:
        needle = p.replace("*", "").replace("/", "")
        if p.lower() not in root_ignore.lower() and needle.lower() not in root_ignore.lower():
            missing.append(p)
    return {"ok": not missing, "missing_patterns": missing, "checked": patterns}


def data_retention(workspace) -> dict:
    """Report data retention inventory; no deletion without explicit user
    approval; honest."""
    ws = Path(workspace)
    inventory = []
    for p in ws.rglob("*"):
        if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts:
            try:
                size = p.stat().st_size; mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat()
            except Exception:
                size = 0; mtime = ""
            inventory.append({"file": str(p.relative_to(ws)), "size": size, "mtime": mtime})
    return {"workspace": str(ws), "n_files": len(inventory), "sample": inventory[:50], "note": "No deletion performed; explicit user approval required; personal data local; render export + delete checklist."}


def export_data(workspace, out_path, kinds=None) -> dict:
    """Export honest local data inventory + files list to JSON; no secrets
    content; no external send."""
    info = data_retention(workspace)
    p = Path(out_path); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(info, indent=2), encoding="utf-8")
    return {"ok": True, "export_path": str(p), "n_files": info["n_files"]}


def delete_data(workspace, patterns=None, confirm=False) -> dict:
    """Delete generated personal data ONLY when confirm=True + explicit
    patterns; no destructive action without approval; preserves master
    CVs + repo source unless explicitly targeted; honest."""
    if not confirm:
        return {"deleted": [], "note": "confirm=True + explicit patterns required; no deletion performed."}
    ws = Path(workspace); patterns = patterns or []
    deleted = []
    for pat in patterns:
        for p in ws.glob(pat):
            if p.is_file():
                p.unlink(); deleted.append(str(p))
            elif p.is_dir():
                shutil.rmtree(p); deleted.append(str(p))
    return {"deleted": deleted, "note": "Only explicitly confirmed + matched paths deleted."}


# ---------- runbook + repo hygiene + env example + LFS + branch protection ----------

ENV_EXAMPLE = """# NZ Jobs Toolkit - environment variables (never commit real values)
# Copy to .env; load in your shell; do NOT commit secrets.

# Source scanning
NZ_SOURCES=seek,linkedin,trademe,govt
NZ_MASTER_CVS=                         # path to Master CVs folder

# Notifications (Section 6; leave blank to keep dry-run / disabled)
SLACK_WEBHOOK_URL=
TEAMS_WEBHOOK_URL=
DISCORD_WEBHOOK_URL=
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASS=
DIGEST_EMAIL_TO=
DIGEST_EMAIL_FROM=

# Automation bridges
ZAPIER_WEBHOOK_URL=
MAKE_WEBHOOK_URL=
N8N_WEBHOOK_URL=

# Local AI (Section 2; optional)
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=nomic-embed-text

# Job scanning
PROFILE_PATH=
MIN_FIT=60
MIN_ATS=70
WEEKS_BACK=3
LIMIT=9999

# Calendar (future; not connected unless verified)
CALENDAR_PROVIDER=
CALENDAR_CLIENT_ID=
CALENDAR_CLIENT_SECRET=
"""

RUNBOOK_MARKDOWN = """# Runbook - NZ Jobs Toolkit

## Local run

```bash
git clone https://github.com/lucifer0096/nz-job-hunt-toolkit.git
cd nz-job-hunt-toolkit
pip install -r NZ-Jobs-Dashboard/requirements.txt
pip install -r NZ-Jobs-Dashboard/requirements-jobhunt.txt
python3 daily_job_hunt.py --limit 9999 --min-fit 60 --weeks-back 3
streamlit run NZ-Jobs-Dashboard/app/app.py
```

## Checks

```bash
python3 NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts/selftest.py
python3 -m py_compile NZ-Jobs-Dashboard/app/app.py daily_job_hunt.py
# render check
```

## Workflows

- `daily-job-hunt` - scheduled 4x daily + dispatch
- `weekly-digest` - weekly digest
- `run-checks` - compile + render + selftest
- `screenshot-checks` - headless screenshot
- `run-app-check` - app check
- `sync-nz-jobs` - NZ job sync

## Privacy

- `Master CVs/` never committed; keep personal CVs local or in private repo
- `.env` never committed; `.env.example` only names
- `applications.xlsx`, `scores.json`, `jds/`, `runs/`, `profile.json` contain
  personal data; keep local-first OR repo-private; verify repo visibility
- secrets in GitHub `Settings > Secrets`; never in logs / commits
- verify accuracy; no fabricated claims; no misrepresentation

## Recovery

- `git pull origin main`
- `streamlit cache clear`
- rebuild tracker: `python3 tracker.py --workspace NZ-Jobs-Dashboard/nz-job-hunt init --force` (would wipe; backup first)
- re-scan: `python3 daily_job_hunt.py --weeks-back 3`
- failure alerts check workflow logs + source health checks + canary checks
- screenshot checks review artefacts

## Retention + export + delete

- export data inventory: `quality_privacy.export_data(workspace, out_path)`
- delete generated outputs only with `delete_data(workspace, patterns, confirm=True)`
- no destructive commands without explicit user approval
"""

GITIGNORE_REQUIRED = [
    "Master CVs/", "Master CVs", ".env", ".env.local", ".streamlit/secrets.toml",
    "CV and Cover letter/", "tailored_cvs/", "cv_versions.json", "letter_versions.json", "__pycache__/", ".venv/",
]

REPO_HYGIENE_CHECKLIST = [
    "No personal CVs committed (`Master CVs/` gitignored)",
    "No `.env`, secrets.toml, API keys, webhook URLs, SMTP creds in commits or logs",
    "Secrets in env + platform secrets; `.env.example` names only",
    "Pre-commit hooks run (trailing-whitespace, end-of-file-fixer, check-yaml, check-added-large-files, black)",
    "Check `git ls-files` for accidental `*.docx`, `*.pdf`, `*.xlsx`, `*.csv` if personal",
    "Run PII + secret scan before pushing",
    "Branch protection on `main`: require PR review + required checks (run-checks, screenshot-checks); no force-push; admins restricted; signed commits if appropriate",
    "`.env.example` committed; `.gitignore` covers outputs + personal data",
    "Runbook current",
    "Dependency review + pinned versions; `pip audit` if available",
    "Honest README + LICENSE + contributing + privacy note",
]

LFS_GUIDE = """## Git LFS for tracker binaries (if sharing)

Repo `.gitattributes` currently routes `*.xlsx`, `*.xls`, `*.csv`, `*.RData`,
etc. to Git LFS **if Git LFS is installed + files are added after attribute
is present**. Existing binaries committed as regular files need an explicit
migration; **not run here without your approval**.

Recommended if shared + large binaries grow:

```bash
git lfs install
# .gitattributes already includes *.xlsx
git add .gitattributes
git lfs migrate import --include="*.xlsx"   # rewrites history - explicit approval + backup first!
git push --force-with-lease                  # explicit approval required; coordinate with collaborators
```

Local-only personal tracker + CVs don't need LFS; keep repo private; do not
commit personal data at all when possible.
"""


def write_repo_hygiene(workspace_repo_root, write_env_example=True, write_runbook=True, runbook_dir=None) -> list[dict]:
    repo = Path(workspace_repo_root)
    outputs = []
    if write_env_example:
        p = repo / ".env.example"; p.write_text(ENV_EXAMPLE, encoding="utf-8"); outputs.append(str(p))
    if write_runbook:
        target_dir = Path(runbook_dir) if runbook_dir else repo
        target_dir.mkdir(parents=True, exist_ok=True)
        p = target_dir / "RUNBOOK.md"; p.write_text(RUNBOOK_MARKDOWN, encoding="utf-8"); outputs.append(str(p))
    return [{"written": x} for x in outputs]


# ---------- tests ----------

def run_selftest() -> dict:
    """Run repo selftest if available; honest output."""
    scripts = Path(__file__).resolve().parent
    selftest = scripts / "selftest.py"
    if not selftest.exists():
        return {"ok": False, "note": "selftest.py not found"}
    try:
        result = subprocess.run([sys.executable, str(selftest)], capture_output=True, text=True, timeout=120)
        return {"ok": result.returncode == 0, "returncode": result.returncode, "stdout": result.stdout[:3000], "stderr": result.stderr[:1000]}
    except Exception as e:
        return {"ok": False, "error": str(e)[:300]}


def run_pytest_if_available(tests_dir="tests", pattern="test_*.py") -> dict:
    """Run pytest if installed; else run unittest discover; honest."""
    tdir = Path(tests_dir)
    if not tdir.exists(): return {"ok": False, "note": "no tests directory"}
    try:
        import pytest  # noqa
        result = subprocess.run([sys.executable, "-m", "pytest", str(tdir), "-q"], capture_output=True, text=True, timeout=300)
        return {"ok": result.returncode == 0, "runner": "pytest", "returncode": result.returncode, "stdout": result.stdout[:3000], "stderr": result.stderr[:1000]}
    except ImportError:
        result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(tdir), "-p", pattern], capture_output=True, text=True, timeout=300)
        return {"ok": result.returncode == 0, "runner": "unittest", "returncode": result.returncode, "stdout": result.stdout[:3000], "stderr": result.stderr[:1000]}
