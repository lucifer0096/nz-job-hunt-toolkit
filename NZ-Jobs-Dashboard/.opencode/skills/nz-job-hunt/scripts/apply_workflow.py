"""Application tracker + workflow (Section 4).

- Kanban stages: Shortlisted / Tailoring / Applied / Interview / Offer /
  Rejected / Skipped; per-stage counts; move cards; notes + attachments
- Dates + reminders: posted + closing + apply-by + follow-up + interview +
  response deadlines; .ics; scheduled reminders; closing in N days
- Interview + outcomes: stage; interviewer + notes; feedback received;
  rejection reason; offer details; salary + benefits; negotiation; outcome
  (accepted/declined/rejected/etc.)
- Conversion funnel: matching -> shortlisted -> applied -> interview ->
  offer; time-to-apply; time-to-response; response rate by source / company
  / title; rejected vs no-response; winning patterns; honest
  insufficient-data
- Application packages: saved CV + cover letter + checklist + JD snapshot
  + scoring snapshot + match/ATS + match/missing + evidence + sections +
  links + metadata + attachments per role; reproducible
- Email integration: scan local .eml + .mbox inbox; classify recruiter
  replies / interview invites / rejections / offers / acknowledgements /
  no-response; link to tracker rows; suggested responses (drafts only).
  No external mailbox connection; no messages sent; no PII scraping from
  mail unless user points at local files.
"""
from __future__ import annotations

import email
import email.utils
import hashlib
import json
import mailbox
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

# ---------- shared ----------

def _norm(x) -> str:
    return re.sub(r"\s+", " ", str(x or "")).strip()


def _norm_key(url) -> str:
    s = str(url or "").strip().lower()
    if not s:
        return ""
    m = re.search(r"/job/(\d+)", s)
    if m:
        return m.group(1)
    return s.split("?")[0].split("#")[0].rstrip("/")


def _str(v):
    if v in (None, ""):
        return ""
    try:
        if v != v:
            return ""
    except Exception:
        pass
    return str(v).strip()


def _num(v, default=0.0):
    try:
        if v in (None, ""):
            return default
        f = float(v)
        return default if f != f else f
    except (TypeError, ValueError):
        return default


def _json_load(p: Path, default):
    try:
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        pass
    return default


def _json_write(p: Path, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _role_key(row) -> str:
    url = _str(row.get("Job URL", "") or row.get("job_url", ""))
    if url:
        return _norm_key(url)
    title = _norm(_str(row.get("Job Title", "") or row.get("title", ""))).lower()
    company = _norm(_str(row.get("Company", "") or row.get("company", ""))).lower()
    return hashlib.md5((title + "|" + company).encode()).hexdigest()[:16]


def _find_row(ws, url_or_key: str):
    key = _norm_key(url_or_key) or _norm(url_or_key).lower()
    headers = [c.value for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(headers) if h}
    JU = col.get("Job URL", 5)
    T = col.get("Job Title", 3)
    C = col.get("Company", 2)
    for r in range(2, ws.max_row + 1):
        url_val = str(ws.cell(r, JU).value or "").strip()
        if _norm_key(url_val) == key or url_val == url_or_key:
            return r, col
        # match title+company key
        title = _norm(str(ws.cell(r, T).value or "")).lower()
        company = _norm(str(ws.cell(r, C).value or "")).lower()
        md5 = hashlib.md5((title + "|" + company).encode()).hexdigest()[:16]
        if md5 == key:
            return r, col
    return None, col


# ---------- Kanban ----------

KANBAN_STAGES = [
    ("Shortlisted", "Shortlisted"),
    ("Tailoring", "Tailoring / ready to tailor"),
    ("Applied", "Submitted / Applied"),
    ("Interview", "Interview"),
    ("Offer", "Offer"),
    ("Rejected", "Rejected"),
    ("Skipped", "Skipped"),
]

STATUS_ALIASES = {
    "submitted": "Applied",
    "applied": "Applied",
    "shortlisted": "Shortlisted",
    "ready (not submitted)": "Tailoring",
    "needs user input": "Tailoring",
    "tailoring": "Tailoring",
    "interview": "Interview",
    "offer": "Offer",
    "rejected": "Rejected",
    "skipped": "Skipped",
    "unconfirmed": "Rejected",  # honest fallback; can adjust
}


def canonical_stage(status) -> str:
    s = _norm(status).lower()
    return STATUS_ALIASES.get(s, s.title() if s else "Shortlisted")


def kanban_board(df: pd.DataFrame, stages=None) -> dict:
    """Group tracker rows into Kanban stages; per-stage counts; honest
    unmatched bucket. No invented rows."""
    stages = stages or [s[0] for s in KANBAN_STAGES]
    board = {s: [] for s in stages}
    board["Other"] = []
    if df is None or df.empty:
        return {**board, "counts": {k: 0 for k in board}, "total": 0}

    for _, row in df.iterrows():
        stage = canonical_stage(row.get("Status", "") or "Shortlisted")
        if stage not in board:
            stage = "Other"
        rdict = row.to_dict()
        board[stage].append(rdict)

    counts = {k: len(v) for k, v in board.items()}
    return {"columns": board, "counts": counts, "total": int(len(df))}


def move_card(workspace, job_url_or_key: str, to_stage: str, notes_append: str = "") -> bool:
    """Move tracker card to stage; optional note append; rebuild sheets.
    `to_stage` one of KANBAN_STAGES keys + synonyms."""
    try:
        from openpyxl import load_workbook
    except ImportError:
        return False
    from tracker import rebuild_workbook  # type: ignore

    tracker_path = Path(workspace) / "applications.xlsx"
    if not tracker_path.exists():
        return False

    target_stage = canonical_stage(to_stage)
    # map canonical Kanban stage -> tracker status value
    stage_to_status = {
        "Shortlisted": "Shortlisted",
        "Tailoring": "Tailoring",
        "Applied": "Submitted",   # existing rebuild uses Submitted; render reads both
        "Interview": "Interview",
        "Offer": "Offer",
        "Rejected": "Rejected",
        "Skipped": "Skipped",
    }
    new_status = stage_to_status.get(target_stage, to_stage)

    wb = load_workbook(tracker_path)
    ws = wb["Applications"] if "Applications" in wb.sheetnames else wb.active
    row_idx, col = _find_row(ws, job_url_or_key)
    if row_idx is None:
        return False
    STATUS = col.get("Status", 11)
    NOTES = col.get("Notes", 12)
    ws.cell(row_idx, STATUS, new_status)
    if notes_append:
        existing = _str(ws.cell(row_idx, NOTES).value)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        appended = (existing + "\n" if existing else "") + f"[{timestamp}] moved to {target_stage}: {notes_append}"
        ws.cell(row_idx, NOTES, appended)
    wb.save(tracker_path)
    try:
        wb2 = load_workbook(tracker_path); rebuild_workbook(wb2, tracker_path)
    except Exception:
        pass
    return True


def add_note(workspace, job_url_or_key: str, note: str, tag="") -> bool:
    try:
        from openpyxl import load_workbook
    except ImportError:
        return False
    tracker_path = Path(workspace) / "applications.xlsx"
    if not tracker_path.exists(): return False
    wb = load_workbook(tracker_path); ws = wb["Applications"]
    row_idx, col = _find_row(ws, job_url_or_key)
    if row_idx is None: return False
    NOTES = col.get("Notes", 12)
    existing = _str(ws.cell(row_idx, NOTES).value)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    appended = (existing + "\n" if existing else "") + f"[{timestamp}]" + (f"[{tag}]" if tag else "") + f" {note}"
    ws.cell(row_idx, NOTES, appended)
    wb.save(tracker_path)
    return True


# ---------- Attachments ----------

def attachments_dir(workspace, job_url_or_key: str) -> Path:
    key = _norm_key(job_url_or_key) or _norm(job_url_or_key)[:50] or "role"
    key = re.sub(r"[^A-Za-z0-9_-]+", "-", key).strip("-")[:60] or "role"
    d = Path(workspace) / "attachments" / key
    d.mkdir(parents=True, exist_ok=True)
    return d


def add_attachment(workspace, job_url_or_key: str, data: bytes, filename: str, kind="other", note="") -> Path:
    """Save attachment bytes under per-role attachments dir + index."""
    d = attachments_dir(workspace, job_url_or_key)
    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "-", filename or "file")[:100] or "file"
    out = d / safe_name
    i = 1
    while out.exists():
        stem = out.stem; suffix = out.suffix
        out = d / f"{stem}-{i}{suffix}"; i += 1
    out.write_bytes(data or b"")

    index_path = d / "index.json"
    index = _json_load(index_path, [])
    index.append({
        "filename": out.name, "kind": kind, "note": note,
        "added_at": datetime.now(timezone.utc).isoformat(), "size": len(data or b""),
    })
    _json_write(index_path, index)
    return out


def list_attachments(workspace, job_url_or_key: str) -> list[dict]:
    d = attachments_dir(workspace, job_url_or_key)
    index = _json_load(d / "index.json", [])
    if not index:
        # list files honestly even without index
        files = [p for p in d.iterdir() if p.is_file() and p.name != "index.json"]
        return [{"filename": p.name, "kind": "other", "note": "", "size": p.stat().st_size, "added_at": ""} for p in files]
    return index


def read_attachment(workspace, job_url_or_key: str, filename: str) -> bytes | None:
    d = attachments_dir(workspace, job_url_or_key)
    p = d / filename
    if p.exists() and p.is_file():
        return p.read_bytes()
    return None


# ---------- Dates + reminders ----------

def _fmt_date(v) -> str:
    if v in (None, ""):
        return ""
    try:
        if v != v: return ""
    except Exception: pass
    try:
        ts = pd.to_datetime(v, errors="coerce")
        if pd.isna(ts): return ""
        return ts.strftime("%Y-%m-%d")
    except Exception:
        return _str(v)


def reminders_path(workspace) -> Path:
    return Path(workspace) / "reminders.json"


def add_reminder(workspace, job_url_or_key: str, reminder_type: str, due_date: str, note="", role_title="", company="") -> dict:
    p = reminders_path(workspace)
    reminders = _json_load(p, [])
    rid = "R" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    entry = {
        "id": rid, "created_at": datetime.now(timezone.utc).isoformat(),
        "job_key": _norm_key(job_url_or_key) or job_url_or_key,
        "role_title": role_title, "company": company,
        "type": reminder_type,   # follow-up / interview / response / closing / apply-by / custom
        "due_date": _fmt_date(due_date) or due_date,
        "note": note, "done": False,
    }
    reminders.append(entry); _json_write(p, reminders)
    return entry


def list_reminders(workspace) -> list[dict]:
    return _json_load(reminders_path(workspace), [])


def check_reminders(workspace, days_ahead: int = 14, include_overdue: bool = True) -> list[dict]:
    reminders = [r for r in list_reminders(workspace) if not r.get("done")]
    today = date.today()
    horizon = today + timedelta(days=days_ahead)
    out = []
    for r in reminders:
        d = _fmt_date(r.get("due_date", ""))
        if not d: 
            continue
        try:
            due = date.fromisoformat(d)
        except Exception:
            continue
        overdue = due < today
        soon = today <= due <= horizon
        if (include_overdue and overdue) or soon:
            r = dict(r); r["overdue"] = overdue; r["due_soon"] = soon; r["days_until"] = (due - today).days
            out.append(r)
    out.sort(key=lambda x: x.get("due_date", ""))
    return out


def reminders_from_tracker(df: pd.DataFrame, days_ahead: int = 14) -> list[dict]:
    """Derive reminders from tracker dates: closing + posted + follow-up
    extraction; honestly only emitted when a date exists."""
    out = []
    if df is None or df.empty: return out
    today = date.today(); horizon = today + timedelta(days=days_ahead)
    for _, row in df.iterrows():
        key = _role_key(row)
        title = _str(row.get("Job Title", "")); company = _str(row.get("Company", ""))
        # Date Closing
        dc = _fmt_date(row.get("Date Closing", ""))
        if dc:
            try:
                due = date.fromisoformat(dc)
                if today <= due <= horizon or due < today:
                    out.append({"type": "closing", "due_date": dc, "role_title": title, "company": company, "job_key": key, "days_until": (due - today).days, "overdue": due < today, "note": "Application closing date"})
            except Exception: pass
        # Apply-by in Notes
        notes = _str(row.get("Notes", ""))
        m = re.search(r"apply by\s+(\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]+\s+\d{4})", notes, re.I)
        if m:
            try:
                from dateutil import parser as _dp
                due = _dp.parse(m.group(1)).date()
                if today <= due <= horizon or due < today:
                    out.append({"type": "apply-by", "due_date": due.isoformat(), "role_title": title, "company": company, "job_key": key, "days_until": (due - today).days, "overdue": due < today, "note": m.group(0)})
            except Exception: pass
    return out


def reminders_to_ics(reminders: list[dict], title_prefix="Reminder") -> str:
    lines = ["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//NZ Jobs Toolkit//EN","CALSCALE:GREGORIAN"]
    for r in reminders:
        d = _fmt_date(r.get("due_date",""))
        if not d: continue
        dstr = d.replace("-", "")
        summary = f"{title_prefix}: {r.get('type','reminder')} - {r.get('role_title','')}" + (f" @ {r['company']}" if r.get("company") else "")
        desc = _str(r.get("note","")).replace("\n"," ")
        lines += ["BEGIN:VEVENT", f"UID:nzjobs-reminder-{r.get('id', abs(hash(d + summary)))}", f"DTSTAMP:{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}", f"DTSTART;VALUE=DATE:{dstr}", f"DTEND;VALUE=DATE:{dstr}", f"SUMMARY:{summary.replace(chr(10),' ')}", f"DESCRIPTION:{desc}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines)


def mark_reminder_done(workspace, reminder_id: str) -> bool:
    p = reminders_path(workspace); reminders = _json_load(p, [])
    for r in reminders:
        if r.get("id") == reminder_id:
            r["done"] = True; _json_write(p, reminders); return True
    return False


# ---------- Interview + outcomes ----------

INTERVIEW_STAGES = [
    "phone_screen", "recruiter_screen", "hiring_manager", "technical",
    "panel", "case_study", "final", "reference_check", "offer_discussion",
]

OUTCOMES = ["pending", "accepted", "declined", "rejected", "offer", "no_response", "withdrawn", "cancelled", "other"]


def interviews_path(workspace) -> Path:
    return Path(workspace) / "interviews.json"


def add_interview(
    workspace, job_url_or_key: str, role_title="", company="",
    interviewer="", interviewer_role="", interview_date="", stage="phone_screen",
    notes="", feedback_received="", rejection_reason="",
    offer_salary=None, offer_benefits="", offer_details="", negotiation_notes="",
    outcome="pending", follow_up_date="",
) -> dict:
    p = interviews_path(workspace); records = _json_load(p, [])
    iid = "I" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    entry = {
        "id": iid, "created_at": datetime.now(timezone.utc).isoformat(),
        "job_key": _norm_key(job_url_or_key) or job_url_or_key,
        "role_title": role_title, "company": company,
        "interviewer": interviewer, "interviewer_role": interviewer_role,
        "interview_date": _fmt_date(interview_date) or interview_date,
        "stage": stage, "notes": notes,
        "feedback_received": feedback_received, "rejection_reason": rejection_reason,
        "offer_salary": offer_salary, "offer_benefits": offer_benefits,
        "offer_details": offer_details, "negotiation_notes": negotiation_notes,
        "outcome": outcome if outcome in OUTCOMES else "other",
        "follow_up_date": _fmt_date(follow_up_date) or follow_up_date,
    }
    records.append(entry); _json_write(p, records); return entry


def list_interviews(workspace, job_url_or_key: str | None = None) -> list[dict]:
    records = _json_load(interviews_path(workspace), [])
    if job_url_or_key:
        key = _norm_key(job_url_or_key) or job_url_or_key
        records = [r for r in records if r.get("job_key") == key]
    return records


def update_interview(workspace, interview_id: str, **fields) -> bool:
    p = interviews_path(workspace); records = _json_load(p, [])
    for r in records:
        if r.get("id") == interview_id:
            r.update({k: v for k, v in fields.items() if v is not None}); _json_write(p, records); return True
    return False


# ---------- Conversion funnel ----------

FUNNEL_STAGES = ["matching", "shortlisted", "applied", "interview", "offer"]

STAGE_FOR_STATUS = {
    "shortlisted": "shortlisted",
    "tailoring": "shortlisted",
    "ready (not submitted)": "shortlisted",
    "needs user input": "shortlisted",
    "submitted": "applied",
    "applied": "applied",
    "interview": "interview",
    "offer": "offer",
    "rejected": "rejected",
    "skipped": "skipped",
    "unconfirmed": "applied",
}


def conversion_funnel(df: pd.DataFrame, match_threshold=60, ats_threshold=70, workspace=None) -> dict:
    """Matching -> shortlisted -> applied -> interview -> offer funnel;
    time-to-apply + time-to-response + rates by source/company/title;
    rejected vs no-response; winning patterns; honest insufficient data."""
    if df is None or df.empty:
        return {"available": False, "reason": "no tracker data", "funnel": [], "note": "no synthetic data"}

    match = df.get("Match Score", pd.Series(dtype="object")).apply(_num)
    ats = df.get("ATS Score", pd.Series(dtype="object")).apply(_num)
    matching_mask = (match >= match_threshold) & (ats >= ats_threshold)

    status = df.get("Status", pd.Series(dtype="object")).fillna("").astype(str).str.lower().str.strip()
    mapped = status.map(lambda s: STAGE_FOR_STATUS.get(s, s))

    # Cumulative funnel
    n_total = len(df)
    n_matching = int(matching_mask.sum())
    n_shortlisted = int(mapped.isin(["shortlisted", "applied", "interview", "offer", "rejected"]).sum())
    n_applied = int(mapped.isin(["applied", "interview", "offer", "rejected"]).sum())
    n_interview = int(mapped.isin(["interview", "offer", "rejected"]).sum())  # rejected assumed post-app; honest simple
    n_offer = int((mapped == "offer").sum())

    # rejected vs no_response
    n_rejected = int((mapped == "rejected").sum())
    n_no_response = max(0, n_applied - n_interview - n_rejected - n_offer)

    funnel = [
        {"stage": "matching", "count": n_matching, "pct_of_total": _pct(n_matching, n_total)},
        {"stage": "shortlisted", "count": n_shortlisted, "pct_of_previous": _pct(n_shortlisted, n_matching), "pct_of_total": _pct(n_shortlisted, n_total)},
        {"stage": "applied", "count": n_applied, "pct_of_previous": _pct(n_applied, n_shortlisted), "pct_of_total": _pct(n_applied, n_total)},
        {"stage": "interview", "count": n_interview, "pct_of_previous": _pct(n_interview, n_applied), "pct_of_total": _pct(n_interview, n_total)},
        {"stage": "offer", "count": n_offer, "pct_of_previous": _pct(n_offer, n_interview), "pct_of_total": _pct(n_offer, n_total)},
    ]

    response_rate = _pct(n_interview + n_rejected + n_offer, n_applied)
    offer_rate = _pct(n_offer, n_applied)
    rejection_rate = _pct(n_rejected, n_applied)

    # time-to-apply + time-to-response from tracker Date + interviews
    time_to_apply = _time_to_apply(df)
    time_to_response = _time_to_response(df, workspace)

    def _group_rate(colname):
        if colname not in df.columns: return []
        applied = df[mapped.isin(["applied","interview","offer","rejected","unconfirmed"])]
        if applied.empty: return []
        responded_idx = applied[mapped[applied.index].isin(["interview","offer","rejected","unconfirmed"])].index
        groups = []
        for key, grp in applied.groupby(applied[colname].fillna("Not specified").astype(str).str.strip().replace("", "Not specified")):
            n = len(grp); resp = sum(1 for i in grp.index if i in responded_idx)
            groups.append({"group": key, "n": int(n), "responses": int(resp), "response_rate": _pct(resp, n)})
        groups.sort(key=lambda x: (x["response_rate"], x["n"]), reverse=True)
        return groups[:15]

    winning_patterns = []
    if n_applied >= 3:
        # which matching + source + title correlate with responded
        responded_mask = mapped.isin(["interview", "offer", "rejected", "unconfirmed"])
        winning_patterns.append({"insight": "Sources with responses", "data": _group_rate("Source")[:5]})
        winning_patterns.append({"insight": "Titles with responses", "data": _group_rate("Job Title")[:5]})
        winning_patterns.append({"insight": "Companies with responses", "data": _group_rate("Company")[:5]})
    else:
        winning_patterns = [{"insight": "honest", "note": "Not enough real applications to identify winning patterns; no synthetic data."}]

    return {
        "available": True,
        "funnel": funnel,
        "totals": {
            "all_tracked": int(n_total), "matching": n_matching, "shortlisted": n_shortlisted,
            "applied": n_applied, "interview": n_interview, "offer": n_offer,
            "rejected": n_rejected, "no_response": n_no_response, "skipped": int((mapped == "skipped").sum()),
        },
        "response_rate": response_rate,
        "offer_rate": offer_rate,
        "rejection_rate": rejection_rate,
        "no_response_rate": _pct(n_no_response, n_applied),
        "time_to_apply_days": time_to_apply,
        "time_to_response_days": time_to_response,
        "response_rate_by_source": _group_rate("Source"),
        "response_rate_by_company": _group_rate("Company"),
        "response_rate_by_title": _group_rate("Job Title"),
        "winning_patterns": winning_patterns,
        "note": "Real tracker outcomes only; rejected counted when tracker marks Rejected; no-response inferred; no synthetic data. Insufficient data shown honestly.",
    }


def _pct(n, d):
    return round(100.0 * n / d, 1) if d else None


def _time_to_apply(df):
    """Days between Date Posted + tracker Date (added) as honest proxy;
    returns stats or honest unavailable."""
    if "Date Posted" not in df.columns or "Date" not in df.columns:
        return {"available": False, "note": "Date Posted + tracker Date needed"}
    applied = df[df.get("Status", pd.Series(dtype="object")).astype(str).str.lower().isin(["submitted","applied","interview","offer","rejected","unconfirmed"])]
    if applied.empty: return {"available": False, "note": "no applied rows"}
    dp = pd.to_datetime(applied["Date Posted"], errors="coerce")
    added = pd.to_datetime(applied["Date"], errors="coerce")
    diffs = (added - dp).dt.days.dropna()
    diffs = diffs[diffs >= 0]
    if diffs.empty: return {"available": False, "note": "no valid date pairs"}
    return {"available": True, "n": int(len(diffs)), "mean_days": float(diffs.mean()), "median_days": float(diffs.median()), "min_days": int(diffs.min()), "max_days": int(diffs.max()), "note": "Proxy uses tracker 'Date' added vs 'Date Posted'; actual applied-on date not stored; honest approximation."}


def _time_to_response(df, workspace=None):
    if not workspace:
        return {"available": False, "note": "workspace needed for interviews.json"}
    interviews = _json_load(Path(workspace) / "interviews.json", [])
    if not interviews:
        return {"available": False, "note": "no interviews recorded"}
    diffs = []
    for iv in interviews:
        idate = _fmt_date(iv.get("interview_date",""))
        if not idate: continue
        # match tracker posting + applied date
        key = iv.get("job_key","")
        tracker_match = None
        if "Job URL" in df.columns:
            tracker_match = df[df["Job URL"].apply(_norm_key) == key]
        applied_proxy = None
        if tracker_match is not None and not tracker_match.empty:
            applied_proxy = _fmt_date(tracker_match.iloc[0].get("Date", ""))
        if applied_proxy:
            try:
                diffs.append((date.fromisoformat(idate) - date.fromisoformat(applied_proxy)).days)
            except Exception: pass
    if not diffs: return {"available": False, "note": "no linked interview dates"}
    s = pd.Series(diffs); s = s[s >= 0]
    if s.empty: return {"available": False, "note": "no valid response diffs"}
    return {"available": True, "n": int(len(s)), "mean_days": float(s.mean()), "median_days": float(s.median()), "note": "Interview date minus tracker date-added proxy; honest approximation."}


# ---------- Application packages ----------

def create_application_package(
    workspace, job_url_or_key: str, role_title="", company="", jd_text="",
    match_score=None, ats_score=None, scoring_snapshot=None,
    checklist_md="", cover_letter_md="", tailored_cv_md="",
    cv_variant_path: str | Path | None = None,
    links=None, notes="", match_skills=None, missing_skills=None,
) -> dict:
    """Build reproducible application package per role; honest empty
    fields when nothing to save; no fabricated content."""
    ws = Path(workspace)
    key = _norm_key(job_url_or_key) or re.sub(r"[^A-Za-z0-9_-]+", "-", (role_title + "-" + company))[:60] or "role"
    safe_key = re.sub(r"[^A-Za-z0-9_-]+", "-", key).strip("-")[:60] or "role"
    pkg_dir = ws / "application_packages" / safe_key
    pkg_dir.mkdir(parents=True, exist_ok=True)

    # JD snapshot
    jd_path = pkg_dir / "job_description.txt"
    if jd_text:
        jd_path.write_text(jd_text, encoding="utf-8")

    # checklist
    checklist_path = pkg_dir / "checklist.md"
    checklist_path.write_text(checklist_md or _default_checklist(role_title, company, match_skills, missing_skills), encoding="utf-8")

    cover_path = pkg_dir / "cover_letter.md"
    if cover_letter_md:
        cover_path.write_text(cover_letter_md, encoding="utf-8")

    cv_path = pkg_dir / "tailored_cv.md"
    if tailored_cv_md:
        cv_path.write_text(tailored_cv_md, encoding="utf-8")

    # CV variant copy
    cv_variant_copied = None
    if cv_variant_path and Path(cv_variant_path).exists():
        src = Path(cv_variant_path); dst = pkg_dir / src.name
        if src.suffix.lower() in {".docx", ".pdf", ".md", ".txt", ".html"}:
            try:
                shutil.copy2(src, dst); cv_variant_copied = str(dst)
            except Exception: pass

    scoring = scoring_snapshot or {}
    scoring = dict(scoring); scoring.update({
        "match_score": match_score if match_score is not None else scoring.get("match_score"),
        "ats_score": ats_score if ats_score is not None else scoring.get("ats_score"),
    })
    _json_write(pkg_dir / "scoring_snapshot.json", scoring)

    metadata = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "job_key": key, "role_title": role_title, "company": company,
        "match_score": match_score, "ats_score": ats_score,
        "match_skills": match_skills or [], "missing_skills": missing_skills or [],
        "notes": notes, "links": links or [],
        "package_dir": str(pkg_dir),
    }
    _json_write(pkg_dir / "metadata.json", metadata)
    _json_write(pkg_dir / "links.json", links or [])

    return {
        "ok": True, "package_dir": str(pkg_dir), "key": key,
        "files": sorted(p.name for p in pkg_dir.iterdir() if p.is_file()),
        "cv_variant_copied": cv_variant_copied,
    }


def _default_checklist(role_title, company, match_skills=None, missing_skills=None) -> str:
    match_skills = match_skills or []; missing_skills = missing_skills or []
    return f"""# Application checklist - {role_title or 'role'}{(' at ' + company) if company else ''}

- [ ] Re-read job description; verify every requirement
- [ ] Tailor master CV (matched skills first; no invented experience)
- [ ] Matched evidence: {', '.join(match_skills[:10]) if match_skills else '(none listed)'}
- [ ] Honestly address gaps; don't claim: {', '.join(missing_skills[:10]) if missing_skills else '(none listed)'}
- [ ] Cover letter tailored + honest can't-claim list checked
- [ ] Keyword coverage + ATS check
- [ ] Contact + recruiter + follow-up schedule
- [ ] Attachments saved
- [ ] Confirm application portal requirements + file format + page length
- [ ] Submit; record date + confirmation + status
"""


def list_application_packages(workspace) -> list[dict]:
    d = Path(workspace) / "application_packages"
    if not d.is_dir(): return []
    out = []
    for p in sorted(d.iterdir()):
        if p.is_dir():
            meta = _json_load(p / "metadata.json", {})
            out.append({"key": p.name, "package_dir": str(p), "files": sorted(f.name for f in p.iterdir() if f.is_file()), **meta})
    return out


def read_application_package(workspace, key: str, filename: str) -> bytes | None:
    d = Path(workspace) / "application_packages" / key
    p = d / filename
    if p.exists() and p.is_file():
        return p.read_bytes()
    return None


# ---------- Email integration (local inbox scan) ----------

EMAIL_CATEGORIES = {
    "interview_invite": re.compile(r"\b(interview|invitation to interview|schedule (a|an)? ?call|book a time|meet(ing)? with|next stage|discuss your application|phone screen|recruiter screen|technical interview|panel interview|case study)\b", re.I),
    "offer": re.compile(r"\b(offer of employment|job offer|pleased to offer|offer letter|we are pleased to offer|formal offer|contract attached)\b", re.I),
    "rejection": re.compile(r"\b(unfortunately|not successful|not be proceeding|not proceeding|not moving forward|other candidates|regret to inform|will not be (progressing|proceeding)|unsuccessful|not shortlisted|position has been filled|no longer (available|considering)|we have decided to pursue)\b", re.I),
    "recruiter_reply": re.compile(r"\b(thanks for (your )?(applying|application)|thank you for applying|we received your application|application received|we are reviewing|shortlisted|thanks for getting in touch)\b", re.I),
    "acknowledgement": re.compile(r"\b(application received|we have received|thank you for your application|application confirmed)\b", re.I),
    "follow_up_needed": re.compile(r"\b(please provide|could you (send|provide)|we need|additional information|references|availability|salary expectations|right to work|visa)\b", re.I),
}


def classify_email(text, subject="") -> dict:
    blob = (subject or "") + "\n" + (text or "")
    category = "other"
    for cat, pat in EMAIL_CATEGORIES.items():
        if pat.search(blob):
            category = cat; break
    # ordering nuance: check rejection/offer/interview first if both; offers usually contain interview words
    if EMAIL_CATEGORIES["offer"].search(blob): category = "offer"
    elif EMAIL_CATEGORIES["rejection"].search(blob): category = "rejection"
    elif EMAIL_CATEGORIES["interview_invite"].search(blob): category = "interview_invite"
    elif EMAIL_CATEGORIES["recruiter_reply"].search(blob): category = "recruiter_reply"
    elif EMAIL_CATEGORIES["acknowledgement"].search(blob): category = "acknowledgement"

    suggested = _suggested_response(category, subject, text)
    return {"category": category, "subject": subject, "suggested_response": suggested}


def _suggested_response(category, subject, text) -> dict:
    title_hint = (subject or "").replace("Re:", "").replace("RE:", "").strip()[:120]
    if category == "interview_invite":
        return {
            "subject": f"Re: {title_hint}",
            "body": "Dear [Name],\n\nThank you for the invitation. I am available at [times]. Please confirm which works.\n\nBest regards,\nRahul Bhaskaran",
        }
    if category == "offer":
        return {
            "subject": f"Re: {title_hint}",
            "body": "Dear [Name],\n\nThank you for the offer. I would like to review the details (salary, benefits, start date, flexible working) and respond by [date].\n\nBest regards,\nRahul Bhaskaran",
        }
    if category == "rejection":
        return {
            "subject": f"Re: {title_hint}",
            "body": "Dear [Name],\n\nThank you for letting me know. I appreciate your time and would welcome any feedback for future applications.\n\nBest regards,\nRahul Bhaskaran",
        }
    if category in ("recruiter_reply", "acknowledgement"):
        return {"subject": f"Re: {title_hint}", "body": "Dear [Name],\n\nThank you for your note. Happy to provide anything further.\n\nBest regards,\nRahul Bhaskaran"}
    if category == "follow_up_needed":
        return {"subject": f"Re: {title_hint}", "body": "Dear [Name],\n\n[Provide requested information - verify accuracy; don't invent].\n\nBest regards,\nRahul Bhaskaran"}
    return {"subject": f"Re: {title_hint}", "body": ""}


def _match_to_tracker(df, subject, body, sender) -> dict | None:
    """Link email to tracker row by company / title keyword match; honest
    returns None when no confident match."""
    if df is None or df.empty: return None
    blob = ((subject or "") + "\n" + (body or "") + "\n" + (sender or "")).lower()
    title_col = "Job Title" if "Job Title" in df.columns else None
    company_col = "Company" if "Company" in df.columns else None
    best = None; best_score = 0
    for _, row in df.iterrows():
        score = 0
        title = _norm(str(row.get(title_col, "") if title_col else "")).lower()
        company = _norm(str(row.get(company_col, "") if company_col else "")).lower()
        if title and title in blob: score += 3
        if company and len(company) > 3 and company in blob: score += 3
        for token in title.split():
            if len(token) > 3 and token in blob: score += 1
        if score > best_score:
            best = row.to_dict(); best_score = score
    if best_score < 2: return None
    best["_match_confidence"] = best_score
    return best


def scan_local_inbox(workspace, inbox_path: str | Path, df: pd.DataFrame | None = None, max_messages=100) -> list[dict]:
    """Scan local .eml files + .mbox + directory of .eml; classify + link;
    returns per-message result; no mailbox connection; no sending."""
    inbox = Path(inbox_path)
    if not inbox.exists():
        return [{"error": f"inbox path not found: {inbox}"}]

    messages = []   # (subject, body, sender, date, raw_path)
    if inbox.is_dir():
        for p in sorted(inbox.glob("*.eml"))[:max_messages]:
            try:
                msg = email.message_from_bytes(p.read_bytes())
                messages.append(_eml_to_record(msg, str(p)))
            except Exception: pass
    elif inbox.suffix.lower() == ".mbox":
        try:
            mb = mailbox.mbox(str(inbox))
            for i, msg in enumerate(mb):
                if i >= max_messages: break
                messages.append(_eml_to_record(msg, str(inbox) + f"#{i}"))
        except Exception: pass
    elif inbox.suffix.lower() in {".eml", ".txt"}:
        try:
            msg = email.message_from_bytes(inbox.read_bytes())
            messages.append(_eml_to_record(msg, str(inbox)))
        except Exception: pass

    results = []
    for rec in messages:
        classification = classify_email(rec["body"], rec["subject"])
        linked = _match_to_tracker(df, rec["subject"], rec["body"], rec["sender"]) if df is not None else None
        results.append({
            "source": rec["source"], "subject": rec["subject"], "sender": rec["sender"], "date": rec["date"],
            "category": classification["category"],
            "linked_role": (linked.get("Job Title") if linked else None),
            "linked_company": (linked.get("Company") if linked else None),
            "linked_job_key": (_role_key(linked) if linked else None),
            "match_confidence": (linked.get("_match_confidence") if linked else 0),
            "suggested_response": classification["suggested_response"],
            "snippet": (rec["body"] or "")[:300],
        })
    return results


def _eml_to_record(msg, source) -> dict:
    subject = _norm(str(msg.get("subject", "") or ""))
    sender = _norm(str(msg.get("from", "") or ""))
    date_hdr = _norm(str(msg.get("date", "") or ""))
    body = _email_body(msg)
    return {"subject": subject, "sender": sender, "date": date_hdr, "body": body, "source": source}


def _email_body(msg) -> str:
    try:
        if msg.is_multipart():
            parts = []
            for part in msg.walk():
                ctype = part.get_content_type()
                if ctype == "text/plain":
                    payload = part.get_payload(decode=True) or b""
                    parts.append(payload.decode(part.get_content_charset() or "utf-8", errors="ignore"))
            if parts: return "\n".join(parts)
            for part in msg.walk():
                if part.get_content_type() == "text/html":
                    payload = part.get_payload(decode=True) or b""
                    raw = payload.decode(part.get_content_charset() or "utf-8", errors="ignore")
                    return re.sub(r"<[^>]+>", " ", raw)
            return ""
        payload = msg.get_payload(decode=True) or b""
        return payload.decode(msg.get_content_charset() or "utf-8", errors="ignore") if payload else str(msg.get_payload() or "")
    except Exception:
        return ""


def create_reminder_from_email(workspace, email_record: dict, due_in_days=3, job_key="") -> dict | None:
    cat = email_record.get("category", "other")
    rtype = {"interview_invite": "interview", "follow_up_needed": "follow-up", "offer": "response", "rejection": "response"}.get(cat)
    if not rtype: return None
    due = (date.today() + timedelta(days=due_in_days)).isoformat()
    return add_reminder(workspace, job_key or email_record.get("linked_job_key", ""), rtype, due, note=f"From email: {email_record.get('subject','')[:120]}")
