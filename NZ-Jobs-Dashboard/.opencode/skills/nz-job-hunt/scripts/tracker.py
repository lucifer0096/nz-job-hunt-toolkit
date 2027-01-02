"""Application tracker (.xlsx) for the NZ job hunt.

Master log: "Applications" sheet. Columns: Date, Company, Job Title, Source, Job
URL, Location, Work Mode, Match Score, Resume Used, Cover Letter, Status, Notes,
ATS Score (column M).

Per-status group sheets are generated from the master: Submitted,
Ready (Not Submitted), Interviews & Outcomes, plus a Filtered sheet
(every Match >= 60 and ATS >= 70 role), a Not Fit sheet (the below-threshold
complement, worst first) and a Summary sheet. This mirrors the
aussie-job-hunt source workflow (group_tracker.py).

    python tracker.py init
    python tracker.py import-scores ../scores.json
    python tracker.py move --url https://... --to Submitted --status Applied
    python tracker.py list --sheet Submitted
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
import unicodedata
from copy import copy
from datetime import date, datetime
from pathlib import Path

try:
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.formatting.rule import CellIsRule, FormulaRule
    from openpyxl.utils import get_column_letter
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "openpyxl is required for the tracker. Install it with:\n  pip install openpyxl"
    ) from exc

MASTER_SHEET = "Applications"
FILTERED_SHEET = "Filtered"
NOT_FIT_SHEET = "Not Fit"
EXPIRED_SHEET = "Expired"
FIT_THRESHOLD = 60.0
ATS_THRESHOLD = 70.0
# Statuses that park a role in Not Fit regardless of its scores. Used when
# Rahul rules a role out (e.g. a support role that is not the kind of work he
# wants) without deleting the row or distorting its Match/ATS scores.
PARKED_STATUSES = {"Skipped", "Not fit", "Not Fit"}
# Statuses that mean Rahul has already applied. Expiry never hides these rows:
# an applied role belongs on the Submitted tab whatever its closing date.
APPLIED_STATUSES = {"Submitted", "Applied"}
GROUPS = [
    ("Submitted", ["Submitted", "Applied"], "2E7D32"),
    ("Ready (Not Submitted)", ["Ready (not submitted)"], "F9A825"),
    ("Interviews & Outcomes", ["Interview", "Offer", "Rejected", "Unconfirmed"], "1565C0"),
]
# Working tabs that are always present. Other group tabs (Interviews & Outcomes)
# are only recreated when they have rows, so a tab the user removed stays removed.
CORE_GROUP_SHEETS = {"Submitted", "Ready (Not Submitted)"}
STATUS_COL = 11  # K - Status in the master sheet (1-based)
MATCH_COL = 8  # H - Match Score in the master sheet (1-based)
ATS_COL = 13  # M - ATS Score in the master sheet (1-based)
FRESHNESS_COL = 16  # P - Freshness Score in the master sheet (1-based)
FRESHNESS_HEADER = "Freshness Score"
PRIORITY_COL = 17  # Q - Priority Score in the master sheet (1-based)
PRIORITY_HEADER = "Priority Score"
ELIGIBILITY_COL = 18  # R - Eligibility gate in the master sheet (1-based)
ELIGIBILITY_HEADER = "Eligibility"
EXPERIENCE_COL = 19  # S - Experience Fit flag (1-based)
EXPERIENCE_HEADER = "Experience Fit"
SALARY_BAND_COL = 20  # T - Salary Band flag (1-based)
SALARY_BAND_HEADER = "Salary Band"
# Ranking blend for Priority Score. Freshness carries the highest weight so the
# newest postings surface first; Match is the secondary signal. Weights must sum
# to 1.0. Change these two numbers to re-tune the ranking.
FRESHNESS_WEIGHT = 0.60
MATCH_WEIGHT = 0.40
# Autofit bounds for the tracker sheets (see _autofit_center).
COL_WIDTH_MIN = 10
COL_WIDTH_MAX = 60
LAST = 2000
# Closing-soon highlight (15 Dec 2026): the Date Closing cell gets its own
# colour so a near deadline stands out from the Match Score row colour.
CLOSING_COL = 15  # O - Date Closing in the master sheet (1-based)
CLOSING_URGENT_DAYS = 3
CLOSING_SOON_DAYS = 7
CLOSING_URGENT_FILL = PatternFill("solid", fgColor="FFC7CE")
CLOSING_SOON_FILL = PatternFill("solid", fgColor="FFEB9C")
CLOSING_URGENT_FONT = Font(color="9C0006", bold=True)
CLOSING_SOON_FONT = Font(color="9C6500", bold=True)

MASTER_COLUMNS = [
    ("Date", 12),
    ("Company", 22),
    ("Job Title", 30),
    ("Source", 14),
    ("Job URL", 46),
    ("Location", 18),
    ("Work Mode", 14),
    ("Match Score", 12),
    ("Resume Used", 18),
    ("Cover Letter", 18),
    ("Status", 18),
    ("Notes", 40),
    ("ATS Score", 12),
    ("Date Posted", 12),
    ("Date Closing", 12),
    ("Freshness Score", 14),
    ("Priority Score", 14),
    ("Eligibility", 26),
    ("Experience Fit", 22),
    ("Salary Band", 18),
]

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(color="FFFFFF", bold=True)


def tracker_path(workspace: str | Path) -> Path:
    return Path(workspace) / "applications.xlsx"


# Canonical tracker locations that must always be kept in sync (user rule,
# 2026-12-10): the WSL repo copy and the local E-drive copy the user opens in
# Excel. Whenever a canonical copy is rebuilt/saved, it is mirrored verbatim
# to the other canonical location(s) when present (plus sibling scores.json).
# Non-canonical paths (temp/test workspaces) never mirror, so tests cannot
# clobber the real trackers. Tests may patch CANONICAL_TRACKER_PATHS.
CANONICAL_TRACKER_PATHS = [
    Path("/home/rahul/repos/nz-job-hunt-toolkit/NZ-Jobs-Dashboard/nz-job-hunt/applications.xlsx"),
    Path("/mnt/e/NZ-Jobs-Dashboard/nz-job-hunt/applications.xlsx"),
    Path("E:/NZ-Jobs-Dashboard/nz-job-hunt/applications.xlsx"),
]


def _resolved(p: Path) -> Path:
    try:
        return Path(p).resolve()
    except Exception:
        return Path(p)


def _sync_tracker_mirrors(saved_path) -> None:
    """Mirror a just-saved canonical tracker (+ sibling scores.json) to the
    other canonical location(s). No-op for non-canonical paths and when the
    mirror destination folder is not mounted/present."""
    saved = _resolved(Path(saved_path))
    canonical = [_resolved(p) for p in CANONICAL_TRACKER_PATHS]
    if saved not in canonical:
        return
    for dest in canonical:
        if dest == saved or not dest.parent.is_dir():
            continue
        try:
            shutil.copyfile(saved, dest)
            src_scores = saved.parent / "scores.json"
            if src_scores.is_file():
                shutil.copyfile(src_scores, dest.parent / "scores.json")
        except OSError:
            continue


def datekey(v):
    """Dates appear as datetime, Excel serial numbers or 'YYYY-MM-DD' text; normalise to ISO text."""
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, (int, float)):
        from datetime import timedelta

        return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat()
    return str(v or "")[:10]


def known(status) -> bool:
    s = str(status or "").strip()
    return any(s in statuses for _, statuses, _ in GROUPS)


def closing_passed(value, today=None) -> bool:
    """True when a role's stated closing date is earlier than today.

    Blank or unparseable closing dates never count as expired: an unknown
    deadline must not hide a role Rahul could still apply for."""
    due = _to_date(value)
    if due is None:
        return False
    return due < (_to_date(today) or date.today())


def closing_soon_fill(value, today=None):
    """(fill, font) for a Date Closing cell that is close, or None.

    Red when the ad closes within CLOSING_URGENT_DAYS (3), amber within
    CLOSING_SOON_DAYS (7). Past and unknown dates get no highlight."""
    due = _to_date(value)
    if due is None:
        return None
    days = (due - (_to_date(today) or date.today())).days
    if days < 0:
        return None
    if days <= CLOSING_URGENT_DAYS:
        return CLOSING_URGENT_FILL, CLOSING_URGENT_FONT
    if days <= CLOSING_SOON_DAYS:
        return CLOSING_SOON_FILL, CLOSING_SOON_FONT
    return None


def _to_date(v):
    """Best-effort date (datetime/date/ISO string/Excel serial) -> date|None."""
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(_fmt_iso_date(v) or "")[:10])
    except Exception:
        return None


def freshness_score(posted_value, today=None):
    """Freshness Score 0-100 from a posted date: 100 today, halving weekly.

    0d=100, 1d=90.6, 2d=82.0, 3d=74.3, 7d=50, 14d=25, 21d=12.5.
    Unknown posted date -> "" (never invented). Future dates clamp to 100."""
    posted = _to_date(posted_value)
    if posted is None:
        return ""
    days = ((_to_date(today) or date.today()) - posted).days
    if days < 0:
        days = 0
    return round(100 * (0.5 ** (days / 7)), 1)


def _posted_ago_days(text):
    """Parse SEEK 'Posted 34m ago' / 'Posted 3h ago' / 'Posted 2d ago' /
    'Posted 1w ago' / 'Posted just now' -> days|None.

    Minutes matter: a role captured 34 minutes after posting is fresh, and
    dropping the stamp would leave its Freshness Score blank and sink it in the
    Priority ranking."""
    import re

    m = re.search(r"Posted\s+(?:(\d+)m|(\d+)h|(\d+)d|(\d+)w)\s*ago", text or "", re.I)
    if not m:
        if re.search(r"Posted\s+just\s+now", text or "", re.I):
            return 0.0
        return None
    if m.group(1):
        return int(m.group(1)) / 1440
    if m.group(2):
        return int(m.group(2)) / 24
    if m.group(3):
        return float(m.group(3))
    return float(m.group(4)) * 7


def _freshness_meta_by_url(workspace: str | Path) -> dict:
    """Map normalized URL key -> {date_posted, ago_days} from workspace JD JSONs."""
    out: dict = {}
    jd_dir = Path(workspace) / "jds"
    if not jd_dir.is_dir():
        return out
    for p in jd_dir.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        key = _norm_key(str(data.get("url", "") or ""))
        if not key or key in out:
            continue
        out[key] = {
            "date_posted": _fmt_iso_date(data.get("date_posted", "")),
            "ago_days": _posted_ago_days(str(data.get("text", "") or "")),
        }
    return out


def _ensure_freshness_column(src, rows, workspace: str | Path) -> None:
    """Add/refresh the Freshness Score column (P) on the master sheet in place."""
    header_values = [c.value for c in src[1]]
    if FRESHNESS_HEADER not in header_values:
        col_idx = len(MASTER_COLUMNS)
        cell = src.cell(1, col_idx, FRESHNESS_HEADER)
        prev = src.cell(1, col_idx - 1)
        if prev.has_style:
            cell.font = copy(prev.font)
            cell.fill = copy(prev.fill)
            cell.alignment = copy(prev.alignment)
            cell.border = copy(prev.border)
        src.column_dimensions[get_column_letter(col_idx)].width = 14
    try:
        meta = _freshness_meta_by_url(workspace)
    except Exception:
        meta = {}
    from datetime import timedelta

    for r in rows:
        url = str(r[4].value or "") if len(r) > 4 else ""
        key = _norm_key(url)
        posted = _to_date(r[13].value) if len(r) > 13 else None  # Date Posted (N)
        m = meta.get(key, {}) if key else {}
        if posted is None:
            posted = _to_date(m.get("date_posted"))
        if posted is None and m.get("ago_days") is not None:
            added = _to_date(r[0].value)  # Date added (A) = JD capture date
            if added is not None:
                posted = added - timedelta(days=float(m["ago_days"]))
        src.cell(row=r[0].row, column=FRESHNESS_COL, value=freshness_score(posted) if posted else "")


def _autofit_center(ws) -> None:
    """Autofit column widths to their content and centre every cell.

    The user formats the tracker this way in Excel (select all, AutoFit Column
    Width, Center). Reapplying it on every rebuild means a rebuild never reverts
    their formatting. Widths are clamped so a long Notes cell cannot push a
    column off the screen; change COL_WIDTH_MAX to allow wider columns.
    """
    from openpyxl.utils import get_column_letter

    used_cols = ws.max_column or 1
    used_rows = ws.max_row or 1
    widths = {}
    for col in range(1, used_cols + 1):
        longest = 0
        for row in range(1, used_rows + 1):
            value = ws.cell(row=row, column=col).value
            if value in (None, ""):
                continue
            longest = max(longest, max(len(line) for line in str(value).split("\n")))
        if not longest:
            continue
        widths[col] = max(COL_WIDTH_MIN, min(longest + 2, COL_WIDTH_MAX))
    for col, width in widths.items():
        dim = ws.column_dimensions[get_column_letter(col)]
        dim.width = width
        dim.bestFit = True
    for row in ws.iter_rows(min_row=1, max_row=used_rows, max_col=used_cols):
        for cell in row:
            cell.alignment = Alignment(horizontal="center", vertical="center")


def priority_score(match_value, freshness_value):
    """Priority Score: 60% Freshness Score + 40% Match Score.

    Freshness carries the highest weight so the freshest roles rank first; Match
    is the secondary signal. Match alone is still shown in its own column.
    Unknown freshness -> Priority = Match (neutral). No match -> ""."""
    if match_value in (None, ""):
        return ""
    try:
        match = float(match_value)
    except (TypeError, ValueError):
        return ""
    if freshness_value in (None, ""):
        return round(match, 1)
    try:
        fresh = float(freshness_value)
    except (TypeError, ValueError):
        return round(match, 1)
    return round(MATCH_WEIGHT * match + FRESHNESS_WEIGHT * fresh, 1)


def _ensure_priority_column(src, rows) -> None:
    """Add/refresh the Priority Score column (Q) from Match + Freshness cells."""
    header_values = [c.value for c in src[1]]
    if PRIORITY_HEADER not in header_values:
        col_idx = len(MASTER_COLUMNS)
        cell = src.cell(1, col_idx, PRIORITY_HEADER)
        prev = src.cell(1, col_idx - 1)
        if prev.has_style:
            cell.font = copy(prev.font)
            cell.fill = copy(prev.fill)
            cell.alignment = copy(prev.alignment)
            cell.border = copy(prev.border)
        src.column_dimensions[get_column_letter(col_idx)].width = 14
    for r in rows:
        match = r[7].value if len(r) > 7 else None  # Match Score (H)
        fresh = r[FRESHNESS_COL - 1].value if len(r) > FRESHNESS_COL - 1 else None
        src.cell(row=r[0].row, column=PRIORITY_COL, value=priority_score(match, fresh))


def _score_fill(score):
    """Light row fill for a Match Score: red (low) -> yellow (~70) -> green (high).

    Mapped over 40..100 so the tracker range (roughly 40-100) uses the full
    gradient. Light fills keep the default black/centre text readable.
    Returns None for a missing/non-numeric score (row left unfilled).
    """
    try:
        value = float(score)
    except (TypeError, ValueError):
        return None
    t = (value - 40.0) / 60.0
    t = max(0.0, min(1.0, t))
    red_c = (245, 110, 110)
    mid_c = (255, 235, 160)
    grn_c = (140, 220, 140)
    if t < 0.5:
        a, b, u = red_c, mid_c, t * 2
    else:
        a, b, u = mid_c, grn_c, (t - 0.5) * 2
    rgb = tuple(round(a[i] + (b[i] - a[i]) * u) for i in range(3))
    return PatternFill("solid", fgColor="".join(f"{c:02X}" for c in rgb))


def _eligibility_gate(jd_text: str, work_rights: str = "unknown", never_claim: str = "", govt: bool = False) -> str:
    """Hard eligibility gate from JD text: Pass / Check: ... / Blocked: ...

    Deliberately NOT blended into Match/Priority: a citizen-only or
    Top-Secret-clearance ad must not average away into a high score.
    An open work visa is neither NZ citizenship nor permanent residency,
    so "citizens or permanent residents" wording blocks it.
    """
    import re

    t = re.sub(r"\s+", " ", (jd_text or "").lower())
    rights = (work_rights or "unknown").strip().lower()
    is_citizen = rights == "citizen"
    is_res_or_cit = rights in ("citizen", "resident")

    # --- Blocked ---
    if re.search(r"(must be|must hold|only|applicants must)[^.]{0,80}(citizens?|permanent residents?)", t) and re.search(
        r"citizens?\s+or\s+(?:new zealand\s+)?permanent\s+residents?", t
    ) and not is_res_or_cit:
        return "Blocked: citizen/PR only"
    if re.search(r"(must hold|must have|must be)[^.]{0,60}(residency or citizenship|citizenship or residency|permanent residency)", t) and not is_res_or_cit:
        return "Blocked: citizen/PR only"
    if re.search(r"must be (?:a )?(?:nz|new zealand) citizen", t) and not is_citizen:
        return "Blocked: NZ citizen only"
    if re.search(r"must be (?:a )?(?:nz|new zealand) (?:permanent )?resident", t) and not is_res_or_cit:
        return "Blocked: NZ resident only"
    if re.search(r"top secret clearance|clearance[^.]{0,60}top secret", t) and not is_citizen:
        return "Blocked: Top Secret clearance"
    if re.search(r"no (visa )?sponsorship|unable to sponsor|cannot sponsor|sponsorship is not available", t) and rights in (
        "needs_sponsorship",
        "student_visa",
        "unknown",
        "",
    ):
        return "Blocked: no sponsorship"

    # --- Check (needs human confirmation; not an automatic blocker) ---
    if re.search(r"security clearance|secret clearance|confidential clearance|nv1|nv2|nv-1|nv-2", t):
        return "Check: security clearance"
    never_l = (never_claim or "").lower()
    if "driver licence" in never_l and re.search(
        r"(current|full|clean)?\s*(nz\s*)?driver'?s licence", t
    ) and re.search(r"licence", t):
        # A licence is mentioned and the profile never-claims it: flag, don't block.
        if re.search(r"(must hold|current|full|clean|required|ability to meet)", t):
            return "Check: driver licence required"
    if re.search(r"police vetting|police check|safety check|character check", t):
        return "Check: police vetting/check"
    if re.search(r"nz citizen|new zealand citizen|nz resident|permanent resident", t):
        return "Check: citizenship/residency wording"
    # Most govt-board ads state no work-rights terms in the ad body at all:
    # the restriction (where one exists) sits in the application form, which
    # the JD fetch does not capture (16 Dec 2026). Flag silence on govt ads
    # instead of passing them quietly; explicit right-to-work wording passes.
    if govt and not re.search(
        r"(legal right to work|right to work in|entitled to work|"
        r"eligible to (work|obtain)|hold a (valid |current )?(work )?visa|"
        r"work visa|working visa|work[ -]?rights)", t):
        return "Check: no work-rights wording in ad"
    return "Pass"


def _ensure_eligibility_column(src, rows, workspace) -> None:
    """Fill the Eligibility gate column (R) on the master sheet from JD texts."""
    workspace = Path(workspace)
    work_rights, never_claim = "unknown", ""
    profile_path = workspace / "profile.json"
    if profile_path.is_file():
        try:
            prof = json.loads(profile_path.read_text(encoding="utf-8", errors="ignore"))
            work_rights = str(prof.get("work_rights", "unknown") or "unknown")
            never_claim = str(prof.get("never_claim", "") or "")
        except Exception:
            pass
    texts: dict = {}
    jd_dir = workspace / "jds"
    if jd_dir.is_dir():
        for p in jd_dir.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                continue
            # Full-URL key: _norm_key collapses every jobs.govt.nz URL to the
            # same key, which would mix up govt JDs.
            key = str(data.get("url", "") or "").strip().lower().rstrip("/")
            if key and key not in texts:
                texts[key] = str(data.get("text", "") or "")
    for r in rows:
        url = str(r[4].value or "") if len(r) > 4 else ""
        key = url.strip().lower().rstrip("/")
        text = texts.get(key, "") if key else ""
        value = _eligibility_gate(text, work_rights, never_claim, govt=("jobs.govt.nz" in url.lower())) if text else "Check: no JD text"
        src.cell(row=r[0].row, column=ELIGIBILITY_COL, value=value)


def _jd_texts_by_full_url(workspace) -> dict:
    """Map full lowercased JD URL -> JD text from workspace/jds/*.json.

    Full URL (not _norm_key): _norm_key collapses every jobs.govt.nz URL
    to the same key, which would mix up govt JDs.
    """
    out: dict = {}
    jd_dir = Path(workspace) / "jds"
    if jd_dir.is_dir():
        for p in jd_dir.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                continue
            key = str(data.get("url", "") or "").strip().lower().rstrip("/")
            if key and key not in out:
                out[key] = str(data.get("text", "") or "")
    return out


_WORD_YEARS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "fifteen": 15, "twenty": 20,
}


def _experience_fit(jd_text: str) -> str:
    """Categorical years fit vs 3.5 relevant field years (+1.5 local = 5).

    Rules (standing instruction, 12 Dec 2026): count the full 5 only where
    the JD states no experience cap/range ceiling below 5; a stated range
    topping out below 5 is Cap-risk and counts-field-years-only (3.5).
    """
    import re

    t = re.sub(r"\s+", " ", (jd_text or "").lower())
    t = re.sub(
        r"\b(" + "|".join(_WORD_YEARS) + r")\b(?=\s*\+?\s*(?:-|to)?\s*(?:\d+\s*)?years?)",
        lambda m: str(_WORD_YEARS[m.group(1)]),
        t,
    )
    matches = re.findall(r"(\d{1,2})\s*\+?\s*(?:-|to)?\s*(\d{1,2})?\s*years?", t)
    values = []
    for low, high in matches:
        values.append(int(low))
        if high:
            values.append(int(high))
    if not values:
        return "Not stated"
    req = min(values)
    ranges = [(int(a), int(b)) for a, b in re.findall(r"(\d{1,2})\s*(?:-|to|–)\s*(\d{1,2})\s*years?", t)]
    cap = any(hi < 5 for _, hi in ranges) or bool(
        re.search(r"(up to|maximum|max\.?)\s*(\d{1,2})\s*years?", t)
        and int(re.search(r"(up to|maximum|max\.?)\s*(\d{1,2})\s*years?", t).group(2)) < 5
    )
    if cap:
        return "Cap-risk (<5y)"
    if req <= 3:
        return "Meets (3.5y)"
    if req <= 5:
        return "Needs full 5y"
    return "Short (6+y)"


def _salary_band(jd_text: str, salary_min=80000, salary_max=100000) -> str:
    """Categorical salary band vs profile target. Not blended into scores."""
    import re

    t = re.sub(r"\s+", " ", (jd_text or "").lower())
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"(?i)(?:title|company|location|employment|url):\s*\S*(?:\s|$)", " ", t)
    t = re.sub(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", " ", t)
    try:
        smin = float(salary_min or 80000)
        smax = float(salary_max or 100000)
    except (TypeError, ValueError):
        smin, smax = 80000.0, 100000.0

    # Hourly rates annualised at 40h/week.
    hourly = re.findall(r"\$\s*(\d+(?:\.\d+)?)\s*(?:per hour|/hr|an hour|per hour)", t)
    amounts: list[float] = []
    for rate in hourly:
        try:
            amounts.append(float(rate) * 2080)
        except ValueError:
            continue
    if not amounts and re.search(r"\b(salary|remuneration|pay|package|per annum|p\.a\.|nzd|rate)\b", t):
        pattern = re.compile(
            r"(?:nzd|nz\$|\$)?\s*(\d{2,3})(?:,(\d{3}))?(k)?"
            r"(?:\s*(?:-|to)\s*(?:nzd|nz\$|\$)?\s*(\d{2,3})(?:,(\d{3}))?(k)?)?",
            re.I,
        )

        def _amt(num, thou, kk):
            if thou:
                return int(num + thou)
            v = int(num)
            return v * 1000 if (kk or len(num) == 2) else v

        for m in pattern.finditer(t):
            lo = _amt(m.group(1), m.group(2), m.group(3))
            if 30000 <= lo <= 400000:
                amounts.append(float(lo))
                if m.group(4):
                    amounts.append(float(_amt(m.group(4), m.group(5), m.group(6))))
    if not amounts:
        return "Not stated"
    lo, hi = min(amounts), max(amounts)
    if hi < smin:
        return "Below floor"
    if hi == smin:
        return "At floor"
    if lo >= smax:
        return "Above target"
    return "Within target"


def _ensure_experience_salary_columns(src, rows, workspace) -> None:
    """Fill Experience Fit (S) and Salary Band (T) flags from JD texts."""
    workspace = Path(workspace)
    salary_min, salary_max = 80000, 100000
    profile_path = workspace / "profile.json"
    if profile_path.is_file():
        try:
            prof = json.loads(profile_path.read_text(encoding="utf-8", errors="ignore"))
            salary_min = prof.get("salary_min", salary_min)
            salary_max = prof.get("salary_max", salary_max)
        except Exception:
            pass
    texts = _jd_texts_by_full_url(workspace)
    for r in rows:
        url = str(r[4].value or "") if len(r) > 4 else ""
        text = texts.get(url.strip().lower().rstrip("/"), "") if url else ""
        if text:
            exp_value = _experience_fit(text)
            sal_value = _salary_band(text, salary_min, salary_max)
        else:
            exp_value, sal_value = "Not stated", "Not stated"
        src.cell(row=r[0].row, column=EXPERIENCE_COL, value=exp_value)
        src.cell(row=r[0].row, column=SALARY_BAND_COL, value=sal_value)


def _color_code_master_rows(ws) -> None:
    """Colour-code Applications data rows by Match Score (entire row fill).

    Applied on every rebuild (standing rule, 12 Dec 2026) so colours always
    reflect the current Match Scores. Header row is left untouched.
    """
    headers = [c.value for c in ws[1]]
    match_col = headers.index("Match Score") + 1 if "Match Score" in headers else MATCH_COL
    close_col = headers.index("Date Closing") + 1 if "Date Closing" in headers else CLOSING_COL
    ncols = len(headers) or ws.max_column
    for r in range(2, ws.max_row + 1):
        fill = _score_fill(ws.cell(row=r, column=match_col).value)
        for c in range(1, ncols + 1):
            cell = ws.cell(row=r, column=c)
            cell.fill = fill if fill is not None else PatternFill(fill_type=None)
        # Overlay the closing-soon colour on the Date Closing cell so an
        # imminent deadline is visible even inside a green Match row.
        closing = ws.cell(row=r, column=close_col)
        hit = closing_soon_fill(closing.value)
        if hit:
            closing.fill, closing.font = hit


def _repair_url_hyperlinks(ws) -> None:
    """Force Job URL hyperlink targets to equal the displayed URL (22 Dec 2026).

    The master-sort snapshot rewrite could leave stale hyperlink targets
    from pre-sort row positions, so clicking a row opened the wrong job.
    The cell value is authoritative: reset the hyperlink from it whenever
    they disagree or the hyperlink is missing. Styles are restored after
    the assignment so link fonts survive.
    """
    headers = [c.value for c in ws[1]]
    url_col = headers.index("Job URL") + 1 if "Job URL" in headers else 5
    for r in range(2, ws.max_row + 1):
        cell = ws.cell(row=r, column=url_col)
        v = cell.value
        if isinstance(v, str) and v.startswith("http"):
            tgt = cell.hyperlink.target if cell.hyperlink else None
            if tgt != v:
                keep = (copy(cell.font), copy(cell.fill), copy(cell.alignment), copy(cell.border))
                cell.hyperlink = v
                cell.font, cell.fill, cell.alignment, cell.border = keep


def _seniority_tier(title) -> int:
    """Preference tier by ad seniority (22 Dec 2026, Rahul): 0 = junior /
    intermediate / normal analyst ads (the roles that work for him),
    1 = senior ads, 2 = lead and above. Senior-titled ads sort below
    tier-0 ads regardless of Priority Score."""
    try:
        from common import SENIORITY_ORDER, detect_seniority
        idx = SENIORITY_ORDER.index(detect_seniority(str(title or "")))
    except Exception:  # noqa: BLE001
        return 0
    inter = SENIORITY_ORDER.index("intermediate")
    if idx <= inter:
        return 0
    if idx == inter + 1:  # senior
        return 1
    return 2


def _shade_top10(ws, count: int = 10) -> None:
    """Graduated green row fills for the top-`count` ranked rows (22 Dec 2026):
    darkest green at rank 1 fading to pale at rank 10, so the apply-first
    block is visible at a glance. Closing-soon overlays are restored after."""
    if ws.max_row < 2:
        return
    dark = (0x54, 0x82, 0x35)
    light = (0xE2, 0xEF, 0xDA)
    ncols = ws.max_column or len(MASTER_COLUMNS)
    for i in range(count):
        r = 2 + i
        if r > ws.max_row:
            break
        t = i / (count - 1) if count > 1 else 0.0
        rgb = tuple(round(dark[j] + (light[j] - dark[j]) * t) for j in range(3))
        fill = PatternFill("solid", fgColor="".join(f"{c:02X}" for c in rgb))
        for c in range(1, ncols + 1):
            ws.cell(row=r, column=c).fill = fill
        closing = ws.cell(row=r, column=CLOSING_COL)
        hit = closing_soon_fill(closing.value)
        if hit:
            closing.fill, closing.font = hit


def _apply_conditional_formatting(ws, last_row=None) -> None:
    """Live Excel conditional-formatting rules (16 Dec 2026) so the key
    warnings stay correct between rebuilds without Rahul sorting or
    filtering columns by hand. Date Closing cells may hold ISO text or real
    dates, hence the IFERROR(DATEVALUE(...), cell) normalisation."""
    last = int(last_row or ws.max_row or 2)
    if last < 2:
        last = 2
    try:  # master sheet persists across rebuilds: replace, never accumulate
        ws.conditional_formatting._cf_rules.clear()
    except Exception:  # noqa: BLE001
        pass

    def rng(col):
        letter = get_column_letter(col)
        return f"{letter}2:{letter}{last}"

    lc = get_column_letter(CLOSING_COL)
    due = f"IFERROR(DATEVALUE(${lc}2),${lc}2)"
    ws.conditional_formatting.add(rng(CLOSING_COL), FormulaRule(
        formula=[f'AND(${lc}2<>"",{due}>=TODAY(),{due}<=TODAY()+3)'],
        fill=CLOSING_URGENT_FILL, font=CLOSING_URGENT_FONT))
    ws.conditional_formatting.add(rng(CLOSING_COL), FormulaRule(
        formula=[f'AND(${lc}2<>"",{due}>=TODAY()+4,{due}<=TODAY()+7)'],
        fill=CLOSING_SOON_FILL, font=CLOSING_SOON_FONT))

    le = get_column_letter(ELIGIBILITY_COL)
    ws.conditional_formatting.add(rng(ELIGIBILITY_COL), FormulaRule(
        formula=[f'LEFT(${le}2,7)="Blocked"'],
        fill=CLOSING_URGENT_FILL, font=CLOSING_URGENT_FONT))
    ws.conditional_formatting.add(rng(ELIGIBILITY_COL), FormulaRule(
        formula=[f'LEFT(${le}2,13)="Check: no wo"'],
        fill=CLOSING_SOON_FILL, font=CLOSING_SOON_FONT))

    lx = get_column_letter(EXPERIENCE_COL)
    ws.conditional_formatting.add(rng(EXPERIENCE_COL), FormulaRule(
        formula=[f'OR(${lx}2="Cap-risk (<5y)",LEFT(${lx}2,5)="Short")'],
        fill=CLOSING_SOON_FILL, font=CLOSING_SOON_FONT))

    ls = get_column_letter(SALARY_BAND_COL)
    ws.conditional_formatting.add(rng(SALARY_BAND_COL), FormulaRule(
        formula=[f'${ls}2="Below floor"'],
        fill=PatternFill("solid", fgColor="FCE4D6"),
        font=Font(color="833C00", bold=True)))

    ws.conditional_formatting.add(rng(PRIORITY_COL), CellIsRule(
        operator="greaterThanOrEqual", formula=["90"],
        fill=PatternFill("solid", fgColor="C6EFCE"),
        font=Font(color="006100", bold=True)))

    warn_font = Font(color="9C0006", bold=True)
    ws.conditional_formatting.add(rng(MATCH_COL), CellIsRule(
        operator="lessThan", formula=["60"], font=warn_font))
    ws.conditional_formatting.add(rng(ATS_COL), CellIsRule(
        operator="lessThan", formula=["70"], font=warn_font))


def _applied_log_norm(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _ingest_applied_log(src, xlsx_path) -> dict:
    """Ingest applied-log.csv (private tracker repo) into master rows (#31).

    Muse appends every submission to applied-log.csv in the private repo
    (date,company,role,channel,source_thread,notes). Each rebuild matches log
    rows to master rows (URL in notes first, else normalised company+role;
    conservative on ambiguity) and marks matches Submitted with the log date
    and channel, so applied roles leave Ready/Filtered. A missing log is a
    no-op; duplicate/already-applied rows are idempotent; unmatched rows are
    reported in the summary and printed, never silently dropped.
    """
    summary = {"rows": 0, "matched": 0, "already_applied": 0, "unmatched": []}
    base = Path(xlsx_path).parent
    log_path = None
    for cand in (base / "tracker-private" / "applied-log.csv", base / "applied-log.csv"):
        if cand.is_file():
            log_path = cand
            break
    if log_path is None:
        return summary
    try:
        with log_path.open(newline="", encoding="utf-8-sig") as fh:
            entries = list(csv.DictReader(fh))
    except Exception as exc:
        print(f"applied-log ingest: cannot read {log_path}: {exc}")
        return summary
    if not entries:
        return summary
    header = {c.value: i for i, c in enumerate(src[1]) if c.value}
    need = {"Date", "Company", "Job Title", "Job URL", "Status", "Notes"}
    if not need.issubset(header):
        print(f"applied-log ingest: master sheet missing columns {sorted(need - set(header))}; skipped")
        return summary
    col = {k: header[k] + 1 for k in need}
    url_index, pair_index = {}, {}
    for rno in range(2, src.max_row + 1):
        url = src.cell(rno, col["Job URL"]).value
        if url:
            url_index.setdefault(_norm_key(url), []).append(rno)
        pair = (_applied_log_norm(src.cell(rno, col["Company"]).value),
                _applied_log_norm(src.cell(rno, col["Job Title"]).value))
        if pair[0] and pair[1]:
            pair_index.setdefault(pair, []).append(rno)
    for e in entries:
        summary["rows"] += 1
        company = str(e.get("company") or "").strip()
        role = str(e.get("role") or "").strip()
        rowno, why = None, ""
        urls = [u.rstrip(').;"') for u in re.findall(r"https?://[^\s,;]+", str(e.get("notes") or ""))]
        for u in urls:
            hits = url_index.get(_norm_key(u), [])
            if len(hits) == 1:
                rowno = hits[0]
                break
            if len(hits) > 1:
                why = f"ambiguous: {len(hits)} rows match URL in notes"
                break
        if rowno is None and not why:
            key = (_applied_log_norm(company), _applied_log_norm(role))
            hits = pair_index.get(key, []) if key[0] and key[1] else []
            if len(hits) == 1:
                rowno = hits[0]
            elif len(hits) > 1:
                why = f"ambiguous: {len(hits)} rows match company+role"
            else:
                why = "no match"
        if rowno is None:
            summary["unmatched"].append((company, role, why or "no match"))
            continue
        status = str(src.cell(rowno, col["Status"]).value or "").strip()
        if status in APPLIED_STATUSES:
            summary["already_applied"] += 1
            continue
        when = str(e.get("date") or "").strip()
        channel = str(e.get("channel") or "").strip() or "applied-log"
        thread = str(e.get("source_thread") or "").strip()
        marker = f"Applied {when} via {channel}" + (f" ({thread})" if thread else "") + " [applied-log]"
        src.cell(rowno, col["Status"]).value = "Submitted"
        if when:
            src.cell(rowno, col["Date"]).value = when[:10] if re.match(r"\d{4}-\d{2}-\d{2}", when) else when
        notes = str(src.cell(rowno, col["Notes"]).value or "")
        src.cell(rowno, col["Notes"]).value = (notes.rstrip(" |") + " | " + marker).strip(" |") if notes else marker
        summary["matched"] += 1
    print(f"applied-log ingest ({log_path.name}): {summary['rows']} rows, "
          f"{summary['matched']} matched, {summary['already_applied']} already-applied, "
          f"{len(summary['unmatched'])} unmatched")
    for company, role, why in summary["unmatched"]:
        print(f"  unmatched: {company} | {role} | {why}")
    return summary


def rebuild_workbook(wb, path) -> dict:
    """Rebuild the per-status group sheets from the master Applications sheet."""
    src = wb[MASTER_SHEET]
    # Ensure Freshness Score column exists (migration for pre-existing files),
    # then collect rows so group/Filtered sheets include it.
    _hdr = [c.value for c in src[1]]
    if FRESHNESS_HEADER not in _hdr:
        _ci = len(MASTER_COLUMNS)
        _cell = src.cell(1, _ci, FRESHNESS_HEADER)
        _prev = src.cell(1, _ci - 1)
        if _prev.has_style:
            _cell.font = copy(_prev.font); _cell.fill = copy(_prev.fill); _cell.alignment = copy(_prev.alignment); _cell.border = copy(_prev.border)
        src.column_dimensions[get_column_letter(_ci)].width = 14
    if PRIORITY_HEADER not in [c.value for c in src[1]]:
        _ci = len(MASTER_COLUMNS)
        _cell = src.cell(1, _ci, PRIORITY_HEADER)
        _prev = src.cell(1, _ci - 1)
        if _prev.has_style:
            _cell.font = copy(_prev.font); _cell.fill = copy(_prev.fill); _cell.alignment = copy(_prev.alignment); _cell.border = copy(_prev.border)
        src.column_dimensions[get_column_letter(_ci)].width = 14
    for _hdr_name, _hdr_width in (
        (ELIGIBILITY_HEADER, 26),
        (EXPERIENCE_HEADER, 22),
        (SALARY_BAND_HEADER, 18),
    ):
        if _hdr_name not in [c.value for c in src[1]]:
            _ci = src.max_column + 1
            _cell = src.cell(1, _ci, _hdr_name)
            _prev = src.cell(1, _ci - 1)
            if _prev.has_style:
                _cell.font = copy(_prev.font); _cell.fill = copy(_prev.fill); _cell.alignment = copy(_prev.alignment); _cell.border = copy(_prev.border)
            src.column_dimensions[get_column_letter(_ci)].width = _hdr_width
    header = [c for c in src[1]]
    widths = {k: v.width for k, v in src.column_dimensions.items()}
    _ingest_applied_log(src, path)
    rows = [r for r in src.iter_rows(min_row=2) if any(c.value not in (None, "") for c in r)]
    _ensure_freshness_column(src, rows, Path(path).parent)
    _ensure_priority_column(src, rows)
    _ensure_eligibility_column(src, rows, Path(path).parent)
    _ensure_experience_salary_columns(src, rows, Path(path).parent)
    _color_code_master_rows(src)
    _repair_url_hyperlinks(src)
    _apply_conditional_formatting(src)

    src.freeze_panes = "A2"
    src.auto_filter.ref = f"A1:{get_column_letter(len(MASTER_COLUMNS))}{src.max_row}"

    for name, statuses, colour in GROUPS:
        picked = [r for r in rows if str(r[STATUS_COL - 1].value or "").strip() in statuses]
        # Core working tabs are always kept; other tabs (e.g. Interviews &
        # Outcomes) are only recreated when they have matching rows, so tabs
        # the user removed stay removed.
        if name not in wb.sheetnames and not picked and name not in CORE_GROUP_SHEETS:
            continue
        if name in wb.sheetnames:
            del wb[name]
        ws = wb.create_sheet(name)
        ws.sheet_properties.tabColor = colour
        for i, h in enumerate(header, 1):
            cell = ws.cell(1, i, h.value)
            scell = src.cell(1, i, h.value)
            cell.font = copy(scell.font)
            cell.fill = copy(scell.fill)
            cell.alignment = copy(scell.alignment)
            cell.border = copy(scell.border)
        if name == "Ready (Not Submitted)":
            # Apply-first order: seniority tier first (junior/intermediate/
            # normal analyst ads ahead of senior, ahead of lead-and-above;
            # 22 Dec 2026), then Priority Score descending within tier.
            def _n(v):
                try:
                    return float(v)
                except (TypeError, ValueError):
                    return 0.0
            picked.sort(key=lambda r: (_seniority_tier(r[2].value if len(r) > 2 else ""),
                                       -_n(r[PRIORITY_COL - 1].value if len(r) > PRIORITY_COL - 1 else None),
                                       -_n(r[MATCH_COL - 1].value if len(r) > MATCH_COL - 1 else None),
                                       -_n(r[FRESHNESS_COL - 1].value if len(r) > FRESHNESS_COL - 1 else None)))
        else:
            picked.sort(key=lambda r: datekey(r[0].value), reverse=True)
        for ri, r in enumerate(picked, 2):
            for ci, c in enumerate(r, 1):
                n = ws.cell(ri, ci, datekey(c.value) if ci == 1 else c.value)
                if c.has_style:
                    n.font = copy(c.font)
                    n.fill = copy(c.fill)
                    n.alignment = copy(c.alignment)
                    n.number_format = c.number_format
                hit = closing_soon_fill(c.value) if ci == CLOSING_COL else None
                if hit:
                    n.fill, n.font = hit
                tgt = c.hyperlink.target if c.hyperlink else None
                if tgt and not any(ch.isspace() for ch in tgt):
                    n.hyperlink = tgt
                elif ci == 5 and isinstance(c.value, str) and str(c.value).startswith("http") and not any(ch.isspace() for ch in str(c.value).strip()):
                    n.hyperlink = c.value
                    n.font = Font(color="0563C1", underline="single")
        for k, w in widths.items():
            ws.column_dimensions[k].width = w
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(MASTER_COLUMNS))}{max(2, len(picked) + 1)}"
        _apply_conditional_formatting(ws)
        if name == "Ready (Not Submitted)":
            _shade_top10(ws)

    # ---------- Filtered sheet (master list + filtered view) ----------
    # Master = Applications (all jobs); Filtered = next tab with only
    # roles meeting match (fit >= FIT_THRESHOLD) and ATS >= ATS_THRESHOLD.
    FIT_COL_IDX = 7   # Column H - Match Score (0-based index)
    ATS_COL_IDX = 12  # Column M - ATS Score (0-based index)

    def _num(v):
        try:
            return float(v) if v not in (None, "") else 0.0
        except (TypeError, ValueError):
            return 0.0

    if FILTERED_SHEET in wb.sheetnames:
        del wb[FILTERED_SHEET]
    fs = wb.create_sheet(FILTERED_SHEET)
    fs.sheet_properties.tabColor = "FF6600"
    for i, h in enumerate(header, 1):
        cell = fs.cell(1, i, h.value)
        scell = src.cell(1, i, h.value)
        cell.font = copy(scell.font)
        cell.fill = copy(scell.fill)
        cell.alignment = copy(scell.alignment)
        cell.border = copy(scell.border)

    def _fit(r):
        return _num(r[FIT_COL_IDX].value if FIT_COL_IDX < len(r) else None)

    def _ats(r):
        return _num(r[ATS_COL_IDX].value if ATS_COL_IDX < len(r) else None)

    def _priority(r):
        return _num(r[PRIORITY_COL - 1].value if PRIORITY_COL - 1 < len(r) else None)

    def _fresh(r):
        return _num(r[FRESHNESS_COL - 1].value if FRESHNESS_COL - 1 < len(r) else None)

    def _citizen_blocked(r):
        # Eligibility gate (filled above from JD text). Any "Blocked" verdict
        # is a hard gate: citizen/PR-only ads and Top Secret clearance roles
        # are not applyable on an open work visa, whatever their scores, so
        # they belong on Not Fit rather than Filtered (12 Dec 2026).
        if ELIGIBILITY_COL - 1 < len(r):
            v = str(r[ELIGIBILITY_COL - 1].value or "")
            return v.startswith("Blocked")
        return False

    # Filter: every role at or above threshold — Match >= 60 and ATS >= 70 —
    # except citizen/PR-only roles and roles Rahul has parked (status Skipped),
    # which go to Not Fit instead (12 Dec 2026). Since 13 Dec 2026 an ad whose
    # closing date has passed while still unapplied is not actionable, so it
    # leaves Filtered as well and stays only in the master sheet.
    def _parked(r):
        return str(r[STATUS_COL - 1].value or "").strip() in PARKED_STATUSES

    CLOSING_COL_IDX = 14  # Column O - Date Closing (0-based index)

    def _expired_unapplied(r):
        """Closing date already passed and Rahul has not applied (13 Dec 2026).

        An expired ad is no longer actionable, so it leaves the working lists.
        Applied roles are exempt: they belong on Submitted whatever the ad says.
        The master row stays in Applications; nothing is deleted.
        """
        status = str(r[STATUS_COL - 1].value or "").strip()
        if status in APPLIED_STATUSES:
            return False
        if CLOSING_COL_IDX >= len(r):
            return False
        return closing_passed(r[CLOSING_COL_IDX].value)

    filtered = [r for r in rows if _fit(r) >= FIT_THRESHOLD and _ats(r) >= ATS_THRESHOLD and not _citizen_blocked(r) and not _parked(r) and not _expired_unapplied(r)]


    # Apply-first order: seniority tier first (22 Dec 2026), then
    # Priority Score descending within tier.
    filtered.sort(key=lambda r: (_seniority_tier(r[2].value if len(r) > 2 else ""),
                                 -_priority(r), -_fit(r), -_fresh(r)))
    for ri, r in enumerate(filtered, 2):
        for ci, c in enumerate(r, 1):
            n = fs.cell(ri, ci, datekey(c.value) if ci == 1 else c.value)
            if c.has_style:
                n.font = copy(c.font)
                n.fill = copy(c.fill)
                n.alignment = copy(c.alignment)
                n.number_format = c.number_format
            hit = closing_soon_fill(c.value) if ci == CLOSING_COL else None
            if hit:
                n.fill, n.font = hit
            tgt = c.hyperlink.target if c.hyperlink else None
            if tgt and not any(ch.isspace() for ch in tgt):
                n.hyperlink = tgt
            elif ci == 5 and isinstance(c.value, str) and str(c.value).startswith("http") and not any(ch.isspace() for ch in str(c.value).strip()):
                n.hyperlink = c.value
                n.font = Font(color="0563C1", underline="single")
    for k, w in widths.items():
        fs.column_dimensions[k].width = w
    fs.freeze_panes = "A2"
    fs.auto_filter.ref = f"A1:{get_column_letter(len(MASTER_COLUMNS))}{max(2, len(filtered) + 1)}"
    _apply_conditional_formatting(fs)
    _shade_top10(fs)

    # ---------- Not Fit sheet (below-threshold roles from the master) ----------
    # Complement of Filtered: every master row with Match < 60 or ATS < 70,
    # plus citizen/PR-only rows however high they score and rows Rahul has
    # parked with a PARKED_STATUSES status (12 Dec 2026; replaces the old
    # Needs User Input tab).
    # Sorted worst Match first so the very lowest scores sit at the top.
    if "Needs User Input" in wb.sheetnames:
        del wb["Needs User Input"]
    if "Skipped" in wb.sheetnames:
        del wb["Skipped"]
    if NOT_FIT_SHEET in wb.sheetnames:
        del wb[NOT_FIT_SHEET]
    nfs = wb.create_sheet(NOT_FIT_SHEET)
    nfs.sheet_properties.tabColor = "B71C1C"
    for i, h in enumerate(header, 1):
        cell = nfs.cell(1, i, h.value)
        scell = src.cell(1, i, h.value)
        cell.font = copy(scell.font)
        cell.fill = copy(scell.fill)
        cell.alignment = copy(scell.alignment)
        cell.border = copy(scell.border)
    not_fit = [
        r
        for r in rows
        if _parked(r)
        or _citizen_blocked(r)
        or not (_fit(r) >= FIT_THRESHOLD and _ats(r) >= ATS_THRESHOLD)
    ]
    not_fit.sort(key=lambda r: (_fit(r), _ats(r)))
    for ri, r in enumerate(not_fit, 2):
        for ci, c in enumerate(r, 1):
            n = nfs.cell(ri, ci, datekey(c.value) if ci == 1 else c.value)
            if c.has_style:
                n.font = copy(c.font)
                n.fill = copy(c.fill)
                n.alignment = copy(c.alignment)
                n.number_format = c.number_format
            hit = closing_soon_fill(c.value) if ci == CLOSING_COL else None
            if hit:
                n.fill, n.font = hit
            tgt = c.hyperlink.target if c.hyperlink else None
            if tgt and not any(ch.isspace() for ch in tgt):
                n.hyperlink = tgt
            elif ci == 5 and isinstance(c.value, str) and str(c.value).startswith("http") and not any(ch.isspace() for ch in str(c.value).strip()):
                n.hyperlink = c.value
                n.font = Font(color="0563C1", underline="single")
    for k, w in widths.items():
        nfs.column_dimensions[k].width = w
    nfs.freeze_panes = "A2"
    nfs.auto_filter.ref = f"A1:{get_column_letter(len(MASTER_COLUMNS))}{max(2, len(not_fit) + 1)}"
    _apply_conditional_formatting(nfs)

    # ---------- Expired sheet (closing date passed, still unapplied) ----------
    # These rows have left Filtered because the ad is no longer actionable
    # (13 Dec 2026). They are listed here, most recently closed first, so
    # nothing Rahul never got to simply disappears from view.
    if EXPIRED_SHEET in wb.sheetnames:
        del wb[EXPIRED_SHEET]
    exs = wb.create_sheet(EXPIRED_SHEET)
    exs.sheet_properties.tabColor = "616161"
    for i, h in enumerate(header, 1):
        cell = exs.cell(1, i, h.value)
        scell = src.cell(1, i, h.value)
        cell.font = copy(scell.font)
        cell.fill = copy(scell.fill)
        cell.alignment = copy(scell.alignment)
        cell.border = copy(scell.border)
    expired = [r for r in rows if _expired_unapplied(r)]
    expired.sort(
        key=lambda r: (
            _to_date(r[CLOSING_COL_IDX].value) if CLOSING_COL_IDX < len(r) else None,
            _fit(r),
        ),
        reverse=True,
    )
    for ri, r in enumerate(expired, 2):
        for ci, c in enumerate(r, 1):
            n = exs.cell(ri, ci, datekey(c.value) if ci == 1 else c.value)
            if c.has_style:
                n.font = copy(c.font)
                n.fill = copy(c.fill)
                n.alignment = copy(c.alignment)
                n.number_format = c.number_format
            hit = closing_soon_fill(c.value) if ci == CLOSING_COL else None
            if hit:
                n.fill, n.font = hit
            tgt = c.hyperlink.target if c.hyperlink else None
            if tgt and not any(ch.isspace() for ch in tgt):
                n.hyperlink = tgt
            elif ci == 5 and isinstance(c.value, str) and str(c.value).startswith("http") and not any(ch.isspace() for ch in str(c.value).strip()):
                n.hyperlink = c.value
                n.font = Font(color="0563C1", underline="single")
    for k, w in widths.items():
        exs.column_dimensions[k].width = w
    exs.freeze_panes = "A2"
    exs.auto_filter.ref = f"A1:{get_column_letter(len(MASTER_COLUMNS))}{max(2, len(expired) + 1)}"
    _apply_conditional_formatting(exs)

    # Summary section (only if the user has kept that tab)
    if "Summary" in wb.sheetnames:
        s = wb["Summary"]
        s.sheet_properties.tabColor = "6A1B9A"
        s.cell(11, 1, "By sheet").font = Font(bold=True)
        for i, (name, statuses, _) in enumerate(GROUPS, start=12):
            f = "+".join(f'COUNTIF({MASTER_SHEET}!K2:K{LAST},"{st}")' for st in statuses)
            s.cell(i, 1, name)
            s.cell(i, 2, "=" + f)

    order = [MASTER_SHEET, FILTERED_SHEET, NOT_FIT_SHEET, EXPIRED_SHEET]
    order = [n for n in order if n in wb.sheetnames]
    if "Summary" in wb.sheetnames:
        order.insert(0, "Summary")
    order += [g[0] for g in GROUPS if g[0] in wb.sheetnames]
    wb._sheets = [wb[n] for n in order] + [x for x in wb._sheets if x.title not in order]
    wb.active = 0
    # Keep the user's spreadsheet formatting: autofit widths, centred cells.
    for ws in wb.worksheets:
        _autofit_center(ws)
    # Master order (22 Dec 2026, Rahul): Priority Score descending so the
    # dark-green (Priority >= 90) rows sit at the top of Applications too,
    # not just on Ready/Filtered. Snapshot every data row's values, styles
    # and hyperlinks, then rewrite the same rows in sorted order in place.
    def _master_key(cells):
        def _n(idx):
            try:
                return float(cells[idx - 1][0])
            except (TypeError, ValueError, IndexError):
                return 0.0
        # Negated tier: the snapshot sort is reverse=True, so tier 0
        # (junior/intermediate/normal) must key highest (22 Dec 2026).
        _title = cells[2][0] if len(cells) > 2 else ""
        return (-_seniority_tier(_title), _n(PRIORITY_COL), _n(MATCH_COL), _n(FRESHNESS_COL))

    _snapshot = []
    for _r in range(2, src.max_row + 1):
        _cells = []
        for _c in range(1, len(MASTER_COLUMNS) + 1):
            _cell = src.cell(row=_r, column=_c)
            _cells.append((
                _cell.value, copy(_cell.font), copy(_cell.fill),
                copy(_cell.alignment), copy(_cell.border), _cell.number_format,
                _cell.hyperlink.target if _cell.hyperlink else None,
            ))
        _snapshot.append((_master_key(_cells), _cells))
    if _snapshot:
        _snapshot.sort(key=lambda item: item[0], reverse=True)
        for _i, (_, _cells) in enumerate(_snapshot, 2):
            for _ci, (_val, _font, _fill, _align, _border, _nf, _tgt) in enumerate(_cells, 1):
                _cell = src.cell(row=_i, column=_ci)
                _cell.value = _val
                if _tgt:
                    _cell.hyperlink = _tgt
                _cell.font = copy(_font)
                _cell.fill = copy(_fill)
                _cell.alignment = copy(_align)
                _cell.border = copy(_border)
                _cell.number_format = _nf
    _repair_url_hyperlinks(src)  # snapshot moves can stale targets: re-force from values

    wb.save(path)
    _sync_tracker_mirrors(path)
    counts = {g[0]: sum(1 for r in rows if str(r[STATUS_COL - 1].value or "").strip() in g[1]) for g in GROUPS}
    return counts, len(rows)


def init_workbook(workspace: str | Path, force: bool = False) -> Path:
    path = tracker_path(workspace)
    if path.exists() and not force:
        print(f"Tracker already exists: {path}")
        return path
    wb = Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet(MASTER_SHEET)
    for i, (name, width) in enumerate(MASTER_COLUMNS, start=1):
        cell = ws.cell(1, i, name)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(MASTER_COLUMNS))}{max(ws.max_row, 1)}"
    s = wb.create_sheet("Summary")
    s.sheet_properties.tabColor = "6A1B9A"
    s.cell(11, 1, "By sheet").font = Font(bold=True)
    for i, (name, statuses, _) in enumerate(GROUPS, start=12):
        s.cell(i, 1, name)
        s.cell(i, 2, "=" + "+".join(f'COUNTIF({MASTER_SHEET}!K2:K{LAST},"{st}")' for st in statuses))
    rebuild_workbook(wb, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    print(f"Created {path}")
    return path


def _open(workspace: str | Path):
    path = tracker_path(workspace)
    if not path.exists():
        init_workbook(workspace)
    return load_workbook(path), path


def _find_master_row(ws, url: str):
    for row in ws.iter_rows(min_row=2):
        if row[4].value and str(row[4].value).strip() == url.strip():
            return row[0].row
    return None


def add_row(workspace: str | Path, sheet: str, values: dict) -> bool:
    wb, path = _open(workspace)
    ws = wb[MASTER_SHEET]
    url = str(values.get("url", "") or "").strip()
    if url and _find_master_row(ws, url):
        print(f"Already in {MASTER_SHEET}: {url}")
        return False
    row = [
        values.get("date_added") or date.today().isoformat(),
        values.get("company", ""),
        values.get("role", ""),
        values.get("source", ""),
        values.get("url", ""),
        values.get("location", ""),
        values.get("work_mode", ""),
        values.get("fit", ""),
        values.get("cv_file", ""),
        values.get("cover_file", ""),
        values.get("status", ""),
        values.get("notes", ""),
        values.get("ats", "") or values.get("fit", ""),  # ATS Score fallback to match score when no separate ATS provided
        values.get("date_posted", ""),   # when the job was originally posted
        values.get("date_closing", ""),  # application close / end date
        values.get("freshness", ""),  # Freshness Score; computed in rebuild_workbook when blank
        values.get("priority", ""),  # Priority Score; computed in rebuild_workbook when blank
    ]
    ws.append(row)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(MASTER_COLUMNS))}{max(ws.max_row, 1)}"
    wb.save(path)
    rebuild_workbook(wb, path)
    print(f"Added to {MASTER_SHEET}: {values.get('role', '')} @ {values.get('company', '')}")
    return True

# ---------- Date meta enrichment ----------

def _norm_key(url) -> str:
    s = str(url or "").strip().lower()
    if not s:
        return ""
    import re
    m = re.search(r"/job/(\d+)", s)
    if m:
        return m.group(1)
    return s.split("?")[0].split("#")[0].rstrip("/")


def _fmt_iso_date(v) -> str:
    """Normalize a date-like value to YYYY-MM-DD string, or ''."""
    if v in (None, ""):
        return ""
    try:
        if v != v:  # NaN / NaT
            return ""
    except Exception:
        pass
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return ""
    try:
        import pandas as pd
        ts = pd.to_datetime(v, errors="coerce")
        if pd.isna(ts):
            return ""
        return ts.strftime("%Y-%m-%d")
    except Exception:
        return str(v).strip()


def _extract_end_date(text) -> str:
    """Best-effort scan rendered job text for a closing / apply-by date."""
    if not text:
        return ""
    import re
    CLOSING_PAT = re.compile(
        r"(?:applications?\s+close[sd]?|applications?\s+will\s+close|closing\s+date|closing|apply\s+by|close\s+date|applications\s+will\s+be\s+open[^.\n]*closing)[^\n.]{0,60}",
        re.I,
    )
    try:
        from dateutil import parser as _dt_parser
        import pandas as pd
    except Exception:
        return ""
    for m in CLOSING_PAT.finditer(text):
        snippet = m.group(0)
        try:
            dt = _dt_parser.parse(snippet, fuzzy=True, default=pd.Timestamp.today().to_pydatetime())
        except Exception:
            continue
        now = pd.Timestamp.today()
        if abs(dt.year - now.year) <= 2:
            return dt.strftime("%Y-%m-%d")
    return ""


def _job_dates_by_url(workspace: str | Path) -> dict:
    """Map normalized job URL key -> {date_posted, date_closing} from gold + JDs."""
    ws_path = Path(workspace)
    out: dict = {}

    def _merge(key, **kw):
        if not key:
            return
        entry = out.setdefault(key, {})
        for k, v in kw.items():
            if v and not entry.get(k):
                entry[k] = v

    # Gold dataset
    for cand in [
        ws_path.parent / "data" / "gold" / "analyst_roles.parquet",
        ws_path.parent.parent / "data" / "gold" / "analyst_roles.parquet",
    ]:
        if cand.exists():
            try:
                import pandas as pd
                df = pd.read_parquet(cand)
                for _, r in df.iterrows():
                    url = str(r.get("Application Link", "") or "").strip()
                    key = _norm_key(url)
                    if not key:
                        continue
                    _merge(
                        key,
                        date_posted=_fmt_iso_date(r.get("Date Posted", "")),
                        date_closing=_fmt_iso_date(r.get("Date Closed", "")),
                    )
            except Exception:
                pass
            break

    # JDs
    jd_dir = ws_path / "jds"
    if jd_dir.is_dir():
        try:
            import json
            for p in jd_dir.glob("*.json"):
                try:
                    data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    continue
                url = str(data.get("url", "") or "").strip()
                key = _norm_key(url)
                if not key:
                    continue
                # rendered companion .txt for end-date scan
                txt_companion = p.with_suffix(".txt")
                rendered = ""
                if txt_companion.exists():
                    try:
                        rendered = txt_companion.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        rendered = ""
                rendered = rendered or str(data.get("text", "") or "")

                _merge(
                    key,
                    date_posted=_fmt_iso_date(data.get("date_posted", "")),
                    date_closing=_fmt_iso_date(data.get("valid_through", "")) or _extract_end_date(rendered),
                )
        except Exception:
            pass

    return out

def import_scores(workspace: str | Path, scores_path: str | Path, sheet: str = "Shortlist",
                  min_score: float = 0) -> None:
    data = json.loads(Path(scores_path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = list(data.values())
    added = 0
    skipped_low = 0
    try:
        date_meta = _job_dates_by_url(workspace)
    except Exception:
        date_meta = {}
    for item in data:
        # Master list: accept scored roles at or above min_score. The Filtered
        # tab then applies ATS >= 70 + match thresholds automatically. Honour
        # min_score here: the CLI/workflow passes --min 60 so low-fit ads do
        # not clutter the tracker.
        try:
            fit_value = float(item.get("fit_score"))
        except (TypeError, ValueError):
            fit_value = None
        if min_score and (fit_value is None or fit_value < float(min_score)):
            skipped_low += 1
            continue
        url = item.get("jd", "") or ""
        key = _norm_key(url)
        meta = date_meta.get(key, {}) if key else {}
        if add_row(workspace, sheet, {
            "company": item.get("company", ""),
            "role": item.get("title", ""),
            "location": item.get("location", ""),
            "fit": item.get("fit_score", ""),
            "ats": item.get("ats_score", ""),
            "url": url,
            "notes": item.get("summary", ""),
            "status": "Shortlisted",
            "date_posted": item.get("date_posted", "") or meta.get("date_posted", ""),
            "date_closing": item.get("date_closing", "") or meta.get("date_closing", ""),
        }):
            added += 1
    print(f"Imported {added} new row(s) into {MASTER_SHEET}" + (f" ({skipped_low} below min {min_score})." if skipped_low else "."))


def move_row(workspace: str | Path, url: str, to_sheet: str, status: str | None = None) -> None:
    wb, path = _open(workspace)
    ws = wb[MASTER_SHEET]
    row_idx = _find_master_row(ws, url)
    if not row_idx:
        raise SystemExit(f"URL not found in {MASTER_SHEET}: {url}")
    values = [c.value for c in ws[row_idx]]
    ws.delete_rows(row_idx, 1)
    if status:
        values[STATUS_COL - 1] = status
    ws.append(values)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(MASTER_COLUMNS))}{max(ws.max_row, 1)}"
    wb.save(path)
    rebuild_workbook(wb, path)
    print(f"Moved {url} -> status {status or '(unchanged)'}")


def list_rows(workspace: str | Path, sheet: str) -> None:
    wb, _ = _open(workspace)
    if sheet not in wb.sheetnames:
        raise SystemExit(f"Unknown sheet {sheet!r}. Choose from {', '.join([g[0] for g in GROUPS])}")
    ws = wb[sheet]
    print(f"{sheet}: {max(ws.max_row - 1, 0)} row(s)")
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not any(row):
            continue
        print(f"  {row[7] or '-':>5}  {row[1] or ''}  {row[2] or ''}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="NZ job application tracker.")
    ap.add_argument("--workspace", default=".", help="folder holding applications.xlsx")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--force", action="store_true")

    p_add = sub.add_parser("add")
    p_add.add_argument("--sheet", default="Shortlist")
    p_add.add_argument("--company", default="")
    p_add.add_argument("--role", default="")
    p_add.add_argument("--location", default="")
    p_add.add_argument("--work-mode", default="")
    p_add.add_argument("--fit", default="")
    p_add.add_argument("--ats", default="")
    p_add.add_argument("--status", default="")
    p_add.add_argument("--url", default="")
    p_add.add_argument("--jd-file", default="")
    p_add.add_argument("--cv-file", default="")
    p_add.add_argument("--cover-file", default="")
    p_add.add_argument("--next-action", default="")
    p_add.add_argument("--deadline", default="")
    p_add.add_argument("--notes", default="")

    p_imp = sub.add_parser("import-scores")
    p_imp.add_argument("scores")
    p_imp.add_argument("--sheet", default="Shortlist")
    p_imp.add_argument("--min", type=float, default=0)

    p_move = sub.add_parser("move")
    p_move.add_argument("--url", required=True)
    p_move.add_argument("--to", required=True)
    p_move.add_argument("--status")

    p_list = sub.add_parser("list")
    p_list.add_argument("--sheet", default="Submitted")

    args = ap.parse_args(argv)
    if args.cmd == "init":
        init_workbook(args.workspace, force=args.force)
    elif args.cmd == "add":
        add_row(args.workspace, args.sheet, vars(args))
    elif args.cmd == "import-scores":
        import_scores(args.workspace, args.scores, args.sheet, args.min)
    elif args.cmd == "move":
        move_row(args.workspace, args.url, args.to, args.status)
    elif args.cmd == "list":
        list_rows(args.workspace, args.sheet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
