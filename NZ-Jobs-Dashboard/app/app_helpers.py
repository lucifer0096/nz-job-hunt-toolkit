"""Pure helpers extracted from app.py (Muse #19, step 1).

Formatting, recommendation-band, freshness and JD-text extraction helpers
with no Streamlit/session dependencies, so they can be unit-tested without
rendering the app. app.py imports these names back for its render paths;
keep this module free of `st` imports.
"""

from __future__ import annotations

import re

import pandas as pd


def format_file_timestamp(file_mtime: float) -> str:
    return (
        pd.to_datetime(file_mtime, unit="s", utc=True)
        .tz_convert("Pacific/Auckland")
        .strftime("%Y-%m-%d %H:%M NZ")
    )


def format_date(value) -> str:
    if pd.isna(value):
        return "N/A"
    return pd.to_datetime(value).strftime("%Y-%m-%d")


def tracker_recommendation(fit, ats) -> str:
    try:
        fit = float(fit)
    except (TypeError, ValueError):
        fit = 0.0
    if fit >= 75:
        base = "Apply"
    elif fit >= 60:
        base = "Consider"
    else:
        base = "Skip"
    try:
        ats = float(ats)
    except (TypeError, ValueError):
        ats = None
    if ats is not None and ats < 60 and base != "Skip":
        return "Tailor first"
    return base


def recommend_action(band: str, fit_score, ats_score) -> str:
    band_l = str(band or "").strip().lower()
    if band_l == "strong":
        return "Apply"
    if band_l == "possible":
        return "Consider"
    if band_l == "skip":
        return "Skip"
    try:
        fit = float(fit_score or 0)
    except (TypeError, ValueError):
        fit = 0.0
    if fit >= 75:
        return "Apply"
    if fit >= 60:
        return "Consider"
    return "Skip"


def freshness_score(posted_value) -> float | None:
    """Freshness Score 0-100: 100 if posted today, halving every 7 days.

    Mirrors tracker.py so the dashboard and the tracker rank freshness the same
    way. Unknown posted date -> None (never invented)."""
    posted = pd.to_datetime(posted_value, errors="coerce")
    if pd.isna(posted):
        return None
    days = (pd.Timestamp.today().normalize() - posted.normalize()).days
    if days < 0:
        days = 0
    return round(100 * (0.5 ** (days / 7)), 1)


def _num(v, default=0.0):
    try:
        if v in (None, ""):
            return default
        f = float(v)
        return default if f != f else f  # NaN check
    except (TypeError, ValueError):
        return default


def _str(v):
    if v is None:
        return ""
    try:
        if v != v:  # NaN
            return ""
    except Exception:
        pass
    return str(v).strip()


SIZE_PAT = re.compile(r"(?<![\d,])([\d][\d,]*\+?)\s*(?:employees|staff|people)\b", re.I)
SIZE_RANGE_PAT = re.compile(r"(?<![\d,])(\d[\d,]*\s*[-\u2013]\s*\d[\d,]*\+?)\s*(?:employees|staff|people)\b", re.I)
SIZE_MORE_PAT = re.compile(r"\b(more than|over)\s+(\d[\d,]*\+?)\s*(?:employees|staff|people)\b", re.I)
SIZE_LESS_PAT = re.compile(r"\b(under|less than|fewer than)\s+(\d[\d,]*\+?)\s*(?:employees|staff|people)\b", re.I)

CLOSING_PAT = re.compile(
    r"(?:applications?\s+close[sd]?|applications?\s+will\s+close|closing\s+date|closing|apply\s+by|close\s+date|applications\s+will\s+be\s+open[^.\n]*closing)[^\n.]{0,60}",
    re.I,
)

LOC_PAT = re.compile(r"Job in ([^\n]+?)\s*-\s*SEEK", re.I)


def _rate_size(num: int) -> str:
    if num < 50:
        return "Small"
    if num < 250:
        return "Medium"
    if num < 1000:
        return "Large"
    return "Enterprise"


def _to_int(raw: str) -> int | None:
    numstr = raw.replace(",", "").replace("+", "").strip()
    try:
        return int(numstr)
    except ValueError:
        return None


def _extract_company_size(text) -> tuple[str, str]:
    text = text or ""

    # Range: e.g. 101-1,000 employees / 1,001-5,000 employees
    m = SIZE_RANGE_PAT.search(text)
    if m:
        raw = m.group(1).strip()
        parts = re.split(r"[-\u2013]", raw)
        nums = [n for n in (_to_int(p) for p in parts) if n is not None]
        if nums:
            estimate = sum(nums) // len(nums)  # midpoint estimate
            return raw + " employees", _rate_size(estimate)

    # More than / over N employees
    m = SIZE_MORE_PAT.search(text)
    if m:
        raw_num = m.group(2)
        num = _to_int(raw_num)
        if num is not None:
            return m.group(0).replace("\n", " ").strip() + "", _rate_size(num + 1)

    # Under / less than / fewer than N employees
    m = SIZE_LESS_PAT.search(text)
    if m:
        raw_num = m.group(2)
        num = _to_int(raw_num)
        if num is not None:
            return m.group(0).strip(), _rate_size(max(0, num - 1))

    # Plain number + employees
    m = SIZE_PAT.search(text)
    if not m:
        return "", "Not specified"
    raw = m.group(1)
    num = _to_int(raw)
    if num is None:
        return raw + " employees", "Not specified"
    return f"{raw} employees", _rate_size(num)


def _extract_end_date(text) -> str:
    if not text:
        return ""
    try:
        from dateutil import parser as _dt_parser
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


def _extract_location(text) -> str:
    m = LOC_PAT.search(text or "")
    return m.group(1).strip() if m else ""


def _format_date(v) -> str:
    if v in (None, "", pd.NaT):
        return ""
    try:
        if v != v:
            return ""
    except Exception:
        pass
    try:
        ts = pd.to_datetime(v, errors="coerce")
        if pd.isna(ts):
            return ""
        return ts.strftime("%Y-%m-%d")
    except Exception:
        return _str(v)


def _days_since(v) -> str:
    if v in (None, ""):
        return ""
    try:
        ts = pd.to_datetime(v, errors="coerce")
        if pd.isna(ts):
            return ""
        return str(int((pd.Timestamp.today() - ts).days))
    except Exception:
        return ""


def _days_until(v) -> str:
    if v in (None, ""):
        return ""
    try:
        ts = pd.to_datetime(v, errors="coerce")
        if pd.isna(ts):
            return ""
        return str(int((ts - pd.Timestamp.today()).days))
    except Exception:
        return ""


def _ics_calendar(df: pd.DataFrame, n: int = 200) -> str:
    """Build .ics calendar for roles with Date Closing (application end dates)."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//NZ Jobs Toolkit//EN",
        "CALSCALE:GREGORIAN",
    ]
    emitted = 0
    for _, row in df.iterrows():
        if emitted >= n:
            break
        end = row.get("Date Closing", "") or row.get("End Date", "")
        if not end or str(end).strip() in ("", "nan"):
            continue
        try:
            dt = pd.to_datetime(end, errors="coerce")
            if pd.isna(dt):
                continue
        except Exception:
            continue
        dstr = dt.strftime("%Y%m%d")
        title = _str(row.get("Job Title", "")) or "Job closing"
        company = _str(row.get("Company", ""))
        match = _num(row.get("Match Score", 0))
        ats = _num(row.get("ATS Score", 0))
        url = _str(row.get("Job URL", ""))
        summary = f"Closing - {title}" + (f" @ {company}" if company else "")
        desc = (
            f"Match {match:.0f} / ATS {ats:.0f}; apply before closing. {url}"
        )
        lines += [
            "BEGIN:VEVENT",
            f"UID:nzjobs-{abs(hash(url + dstr))}@nz-job-hunt-toolkit",
            f"DTSTAMP:{pd.Timestamp.utcnow().strftime('%Y%m%dT%H%M%SZ')}",
            f"DTSTART;VALUE=DATE:{dstr}",
            f"DTEND;VALUE=DATE:{dstr}",
            f"SUMMARY:{summary.replace(chr(10),' ')}",
            f"DESCRIPTION:{desc.replace(chr(10),' ')}",
            f"URL:{url}" if url else "X-EMPTY:1",
            "END:VEVENT",
        ]
        emitted += 1
    lines.append("END:VCALENDAR")
    return "\r\n".join(l for l in lines if not l.startswith("X-EMPTY"))


def _mailto_draft(row: pd.Series) -> str:
    """Build a mailto: draft for expressing interest in a role."""
    import urllib.parse
    title = _str(row.get("Job Title", ""))
    company = _str(row.get("Company", "")) or "the organisation"
    url = _str(row.get("Job URL", ""))
    match_skills = _str(row.get("Match Skills", ""))
    subject = f"Application interest: {title}"
    body_lines = [
        f"Dear {company} hiring team,",
        "",
        f"I am writing to express my interest in the {title} role" + (f" at {company}" if company else "") + ".",
        "",
        "My background includes relevant experience in data analysis, reporting, business analysis, "
        "and application support, with matched skills including: " + (match_skills or "SQL, Excel, reporting, stakeholder engagement") + ".",
        "",
        "Please find my CV attached. I would welcome the opportunity to discuss fit.",
        "",
        "Kind regards,",
        "Rahul Bhaskaran",
    ]
    if url:
        body_lines += ["", "Role link:", url]
    return "mailto:?subject=" + urllib.parse.quote(subject) + "&body=" + urllib.parse.quote("\n".join(body_lines))
