"""Insights + reporting (Section 5).

- Weekly + monthly digest: new matching; closing soon; source quality;
  pipeline health; top companies + roles; score trends; what changed
- Board / source performance: matching + responsive + interview + offer
  + rejected + no-response + applied + conversion by source
- Company insights: repeat employers; hiring velocity; work mode; salary;
  location; company size; NZ presence; matching; honest no external
  industry/website/rating enrichment unless data file provided
- Location + work-mode + salary + seniority dashboards
- Market trends: title + skill + salary + location trends over weeks;
  new keyword emergence; honest insufficient history
- Snapshot + run history: persistent run logs; per-day + weekly compare;
  diffs (new + removed + score changes + matching counts); no synthetic
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

# ---------- helpers ----------

def _str(v):
    if v in (None, ""):
        return ""
    try:
        if v != v: return ""
    except Exception: pass
    return str(v).strip()


def _num(v, default=0.0):
    try:
        if v in (None, ""): return default
        f = float(v)
        return default if f != f else f
    except (TypeError, ValueError):
        return default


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


def _matching_mask(df, match_threshold=60, ats_threshold=70):
    match = df.get("Match Score", pd.Series(dtype="object")).apply(_num) if "Match Score" in df.columns else pd.Series([0]*len(df))
    ats = df.get("ATS Score", pd.Series(dtype="object")).apply(_num) if "ATS Score" in df.columns else pd.Series([0]*len(df))
    return (match >= match_threshold) & (ats >= ats_threshold)


def _applied_mask(df):
    status = df.get("Status", pd.Series(dtype="object")).fillna("").astype(str).str.lower().str.strip() if "Status" in df.columns else pd.Series(dtype="object")
    return status.isin(["submitted", "applied", "interview", "offer", "rejected", "unconfirmed"])


def _interview_mask(df):
    status = df.get("Status", pd.Series(dtype="object")).fillna("").astype(str).str.lower().str.strip() if "Status" in df.columns else pd.Series(dtype="object")
    return status.isin(["interview", "offer", "rejected", "unconfirmed"])   # rejected honest inferred post-app


def _offer_mask(df):
    status = df.get("Status", pd.Series(dtype="object")).fillna("").astype(str).str.lower().str.strip() if "Status" in df.columns else pd.Series(dtype="object")
    return status == "offer"


def _rejected_mask(df):
    status = df.get("Status", pd.Series(dtype="object")).fillna("").astype(str).str.lower().str.strip() if "Status" in df.columns else pd.Series(dtype="object")
    return status == "rejected"


def _responded_mask(df):
    return _interview_mask(df) | _offer_mask(df) | _rejected_mask(df)


def _non_empty(series):
    s = series.fillna("").astype(str).str.strip() if isinstance(series, pd.Series) else pd.Series(dtype="object")
    return s[(s != "") & (s.str.lower() != "nan")]


def _snapshots(workspace) -> list[dict]:
    runs = Path(workspace) / "runs" if workspace else Path("runs")
    out = []
    if not runs.is_dir(): return out
    for p in sorted(runs.glob("snapshot-*.json")):
        try: out.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception: pass
    # timestamp sort
    out.sort(key=lambda x: x.get("timestamp", ""))
    return out


def _jd_texts(workspace) -> list[dict]:
    jd_dir = (Path(workspace) / "jds") if workspace else Path("jds")
    out = []
    if not jd_dir.is_dir(): return out
    for p in sorted(jd_dir.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            data["_file_mtime"] = p.stat().st_mtime
            data["_file_day"] = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%d")
            out.append(data)
        except Exception: pass
    return out


# ---------- digest ----------

def digest(df: pd.DataFrame, period="weekly", workspace=None, match_threshold=60, ats_threshold=70, n=10) -> dict:
    """Weekly + monthly digest. Real data; honest insufficient history."""
    if df is None or df.empty:
        return {"available": False, "reason": "no tracker data", "period": period}

    days = 7 if period == "weekly" else 30 if period == "monthly" else int(period) if str(period).isdigit() else 7
    today = date.today(); cutoff = today - timedelta(days=days)

    matching = df[_matching_mask(df, match_threshold, ats_threshold)].copy()

    # New matching in period (Date Posted or tracker Date in period)
    new_matching = matching
    if "Date Posted" in matching.columns:
        dp = pd.to_datetime(matching["Date Posted"], errors="coerce")
        new_matching = matching[dp.isna() | (dp >= pd.Timestamp(cutoff))]
    elif "Date" in matching.columns:
        added = pd.to_datetime(matching["Date"], errors="coerce")
        new_matching = matching[added.isna() | (added >= pd.Timestamp(cutoff))]

    # Closing soon
    closing_soon = pd.DataFrame()
    if "Date Closing" in df.columns:
        dc = pd.to_datetime(df["Date Closing"], errors="coerce")
        horizon = today + timedelta(days=14 if period == "weekly" else 30)
        today_ts = pd.Timestamp(today)
        horizon_ts = pd.Timestamp(horizon)
        closing_soon = df[dc.notna() & (dc >= today_ts) & (dc <= horizon_ts)].sort_values("Date Closing").head(n)

    source_quality = _source_performance(df, workspace)
    pipeline_health = _pipeline_health(df)
    top_companies = _top_companies(matching, n)
    top_roles = _top_roles(matching, n)
    score_trends = _score_trends(workspace, period, df)
    what_changed = _what_changed(workspace, df, period, matching_count=len(matching))

    return {
        "available": True,
        "period": period,
        "days": days,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "new_matching": _rows(new_matching, n),
        "new_matching_count": int(len(new_matching)),
        "matching_total": int(len(matching)),
        "matching_total_all": int(_matching_mask(df, match_threshold, ats_threshold).sum()),
        "closing_soon": _rows(closing_soon, n),
        "closing_soon_count": int(len(closing_soon)),
        "source_quality": source_quality,
        "pipeline_health": pipeline_health,
        "top_companies": top_companies,
        "top_roles": top_roles,
        "score_trends": score_trends,
        "what_changed": what_changed,
        "note": "Real tracker + run snapshot data; no synthetic results. Historical trends render when snapshots exist.",
    }


def _rows(df, n):
    if df is None or len(df) == 0: return []
    cols = [c for c in ["Company","Job Title","Match Score","ATS Score","Recommended Fit","Source","Location","Work Mode","Date Posted","Date Closing","Status","Job URL"] if c in df.columns]
    try:
        return df[cols].head(n).to_dict("records") if cols else df.head(n).to_dict("records")
    except Exception:
        return df.head(n).to_dict("records")


def _top_companies(df, n=10):
    if df is None or df.empty or "Company" not in df.columns: return []
    companies = _non_empty(df["Company"])
    companies = companies[companies.str.lower() != "not specified"]
    if companies.empty: return []
    return [{"company": k, "roles": int(v)} for k, v in companies.value_counts().head(n).items()]


def _top_roles(df, n=10):
    if df is None or df.empty or "Job Title" not in df.columns: return []
    titles = _non_empty(df["Job Title"])
    if titles.empty: return []
    return [{"role": k, "roles": int(v)} for k, v in titles.value_counts().head(n).items()]


def _pipeline_health(df):
    if df is None or df.empty: return {"available": False}
    total = len(df)
    matching = int(_matching_mask(df).sum())
    applied = int(_applied_mask(df).sum())
    interview = int(_interview_mask(df).sum())
    offer = int(_offer_mask(df).sum())
    rejected = int(_rejected_mask(df).sum())
    skipped = int((df.get("Status", pd.Series(dtype="object")).astype(str).str.strip().str.lower() == "skipped").sum())
    recent_7d = 0
    if "Date Posted" in df.columns:
        dp = pd.to_datetime(df["Date Posted"], errors="coerce")
        recent_7d = int((dp >= pd.Timestamp.today() - pd.Timedelta(days=7)).sum())
    closing_14d = 0
    if "Date Closing" in df.columns:
        dc = pd.to_datetime(df["Date Closing"], errors="coerce")
        today = pd.Timestamp.today(); horizon = today + pd.Timedelta(days=14)
        closing_14d = int((dc.notna() & (dc >= today) & (dc <= horizon)).sum())
    return {
        "available": True, "total_roles": int(total), "matching": matching,
        "applied": applied, "interview": interview, "offer": offer, "rejected": rejected, "skipped": skipped,
        "new_last_7_days": recent_7d, "closing_next_14_days": closing_14d,
        "apply_rate": _pct(applied, matching), "response_rate": _pct(_responded_mask(df).sum(), applied),
    }


def _pct(n, d):
    return round(100.0 * n / d, 1) if d else None


def _score_trends(workspace, period="weekly", df=None):
    snaps = _snapshots(workspace)
    if len(snaps) < 1:
        return {"available": False, "note": "no run snapshots; honest no synthetic history", "snapshots": 0}
    days = 7 if period == "weekly" else 30 if period == "monthly" else 7
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    period_snaps = [s for s in snaps if (s.get("timestamp","") >= cutoff)] or snaps
    first = period_snaps[0]; last = period_snaps[-1]
    return {
        "available": True,
        "snapshots": len(snaps),
        "snapshots_in_period": len(period_snaps),
        "matching_delta": (last.get("matching_roles",0) or 0) - (first.get("matching_roles",0) or 0),
        "total_delta": (last.get("total_roles",0) or 0) - (first.get("total_roles",0) or 0),
        "avg_match_delta": round((last.get("avg_match",0) or 0) - (first.get("avg_match",0) or 0), 1),
        "avg_ats_delta": round((last.get("avg_ats",0) or 0) - (first.get("avg_ats",0) or 0), 1),
        "matching_start": first.get("matching_roles",0),
        "matching_end": last.get("matching_roles",0),
        "history": period_snaps[-30:],
    }


def _what_changed(workspace, df, period="weekly", matching_count=None):
    snaps = _snapshots(workspace)
    if len(snaps) < 1:
        return {"available": False, "note": "no snapshots to diff", "new": [], "removed": [], "score_changes": []}
    days = 7 if period == "weekly" else 30 if period == "monthly" else 7
    # find snapshot at/before cutoff or earliest
    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=days)
    baseline = snaps[0]
    for s in snaps:
        try:
            ts = datetime.fromisoformat(str(s.get("timestamp","")).replace("Z","+00:00"))
            if ts <= cutoff_dt:
                baseline = s
            else:
                break
        except Exception:
            pass
    latest = snaps[-1]

    matching_change = (matching_count or 0) - (baseline.get("matching_roles",0) or 0)
    return {
        "available": True,
        "baseline_timestamp": baseline.get("timestamp",""),
        "latest_timestamp": latest.get("timestamp",""),
        "matching_count_change": matching_change,
        "total_count_change": (latest.get("total_roles",0) or 0) - (baseline.get("total_roles",0) or 0),
        "avg_match_change": round((latest.get("avg_match",0) or 0) - (baseline.get("avg_match",0) or 0), 1),
        "avg_ats_change": round((latest.get("avg_ats",0) or 0) - (baseline.get("avg_ats",0) or 0), 1),
        "apply_count_change": (latest.get("apply_count",0) or 0) - (baseline.get("apply_count",0) or 0),
        # per-role diffs require URL-level snapshots; honestly note limitation
        "new": [], "removed": [], "score_changes": [],
        "note": "Aggregate diffs from run snapshots. Per-role new/removed + score changes render when URL-level snapshots are saved.",
    }


# ---------- Source / board performance ----------

def _source_performance(df, workspace=None):
    if df is None or df.empty or "Source" not in df.columns: return []
    sources = _non_empty(df["Source"]).str.lower().replace("", "unknown")
    matching_mask = _matching_mask(df)
    applied_mask = _applied_mask(df)
    interview_mask = _interview_mask(df)
    offer_mask = _offer_mask(df)
    rejected_mask = _rejected_mask(df)
    responded_mask = _responded_mask(df)
    skipped_mask = (df.get("Status", pd.Series(dtype="object")).astype(str).str.strip().str.lower() == "skipped") if "Status" in df.columns else pd.Series([False]*len(df))
    match_scores = df.get("Match Score", pd.Series(dtype="object")).apply(_num) if "Match Score" in df.columns else pd.Series([0]*len(df))
    ats_scores = df.get("ATS Score", pd.Series(dtype="object")).apply(_num) if "ATS Score" in df.columns else pd.Series([0]*len(df))

    rows = []
    for source in sorted(set(sources.tolist())):
        src_mask = sources.reindex(df.index, fill_value="unknown") == source
        n = int(src_mask.sum())
        if n == 0: continue
        n_matching = int((src_mask & matching_mask).sum())
        n_applied = int((src_mask & applied_mask).sum())
        n_interview = int((src_mask & interview_mask).sum())
        n_offer = int((src_mask & offer_mask).sum())
        n_rejected = int((src_mask & rejected_mask).sum())
        n_responded = int((src_mask & responded_mask).sum())
        n_skipped = int((src_mask & skipped_mask).sum())
        n_no_response = max(0, n_applied - n_responded - n_offer + n_offer)  # applied - responded
        n_no_response = max(0, n_applied - n_responded)
        rows.append({
            "source": source,
            "roles": n,
            "matching": n_matching,
            "matching_rate": _pct(n_matching, n),
            "applied": n_applied,
            "interview": n_interview,
            "offer": n_offer,
            "rejected": n_rejected,
            "no_response": n_no_response,
            "responded": n_responded,
            "skipped": n_skipped,
            "response_rate": _pct(n_responded, n_applied),
            "offer_rate": _pct(n_offer, n_applied),
            "matching_to_apply_rate": _pct(n_applied, n_matching),
            "avg_match": round(float(match_scores[src_mask].mean()), 1) if src_mask.any() else None,
            "avg_ats": round(float(ats_scores[src_mask].mean()), 1) if src_mask.any() else None,
        })
    rows.sort(key=lambda x: (x["matching"], x["roles"]), reverse=True)
    return rows


def source_performance(df, workspace=None):
    return _source_performance(df, workspace)


# ---------- Company insights ----------

def company_insights(df, n=20, workspace=None) -> dict:
    if df is None or df.empty or "Company" not in df.columns:
        return {"available": False, "note": "no company data"}

    company_series = _non_empty(df["Company"])
    company_series = company_series[company_series.str.lower() != "not specified"]
    if company_series.empty:
        return {"available": False, "note": "no company names"}

    company_col = df["Company"].fillna("").astype(str).str.strip().replace("", "Not specified")
    matching_mask = _matching_mask(df)
    applied_mask = _applied_mask(df)

    repeat = company_series.value_counts()
    repeat_employers = [{"company": k, "roles": int(v)} for k, v in repeat[repeat >= 2].head(n).items()]

    # hiring velocity (postings per week per company)
    velocity = []
    if "Date Posted" in df.columns:
        tmp = df.copy(); tmp["Company"] = company_col
        dp = pd.to_datetime(tmp["Date Posted"], errors="coerce").dropna()
        if len(dp):
            span_days = max(1, (dp.max() - dp.min()).days or 1); weeks = max(1, span_days / 7)
            counts = tmp.loc[pd.to_datetime(tmp["Date Posted"], errors="coerce").notna(), "Company"].value_counts()
            velocity = [{"company": k, "postings_per_week": round(v / weeks, 2), "postings": int(v)} for k, v in counts.head(n).items()]
            velocity.sort(key=lambda x: x["postings_per_week"], reverse=True)

    def _group_col(colname):
        if colname not in df.columns: return []
        groups = []
        for key, grp in df.groupby(df[colname].fillna("Not specified").astype(str).str.strip().replace("", "Not specified")):
            groups.append({"group": key, "roles": int(len(grp))})
        groups.sort(key=lambda x: x["roles"], reverse=True); return groups[:n]

    # salary (known Salary Min/Max + extracted)
    salary = {}
    if "Salary Min" in df.columns:
        sal_min = df["Salary Min"].apply(_num); sal_max = df["Salary Max"].apply(_num) if "Salary Max" in df.columns else sal_min
        known = (sal_min > 0) | (sal_max > 0)
        salary = {
            "known_count": int(known.sum()),
            "avg_min": round(float(sal_min[sal_min > 0].mean()), 0) if (sal_min > 0).any() else None,
            "avg_max": round(float(sal_max[sal_max > 0].mean()), 0) if (sal_max > 0).any() else None,
            "min_floor": round(float(sal_min[sal_min > 0].min()), 0) if (sal_min > 0).any() else None,
            "max_ceiling": round(float(sal_max[sal_max > 0].max()), 0) if (sal_max > 0).any() else None,
        }

    location = _group_col("Location")
    work_mode = _group_col("Work Mode")
    company_size = _group_col("Company Size Rating")
    source = _group_col("Source")

    matching_by_company = []
    if matching_mask.any():
        mdf = df[matching_mask]; mcomp = mdf["Company"].fillna("").astype(str).str.strip()
        mcomp = mcomp[(mcomp != "") & (mcomp.str.lower() != "nan") & (mcomp != "Not specified")]
        matching_by_company = [{"company": k, "matching_roles": int(v)} for k, v in mcomp.value_counts().head(n).items()]

    nz_presence = 0
    if "Location" in df.columns:
        loc = df["Location"].fillna("").astype(str).str.lower()
        nz_terms = ["auckland","wellington","christchurch","hamilton","tauranga","dunedin","nz","new zealand","remote","hybrid","napier","nelson","queenstown","palmerston north","rotorua","invercargill","whangarei","taranaki"]
        nz_presence = int(loc.apply(lambda x: any(t in x for t in nz_terms)).sum())

    return {
        "available": True,
        "n_companies": int(company_series.nunique()),
        "repeat_employers": repeat_employers,
        "hiring_velocity": velocity,
        "matching_by_company": matching_by_company,
        "work_mode": work_mode,
        "salary": salary,
        "location": location[:n],
        "company_size_rating": company_size,
        "source": source,
        "nz_presence_count": nz_presence,
        "industry": [],  # honest: no external industry enrichment
        "website": [],   # honest: no external website
        "rating": [],    # honest: no external employer ratings
        "note": "Company size extracted from listings when stated. Industry + website + employer rating need external enrichment file; honestly not invented.",
    }


# ---------- dashboards ----------

def location_dashboard(df, n=20):
    if df is None or df.empty or "Location" not in df.columns: return []
    loc = _non_empty(df["Location"]); 
    if loc.empty: return []
    return [{"location": k, "roles": int(v)} for k, v in loc.value_counts().head(n).items()]


def work_mode_dashboard(df):
    if df is None or df.empty or "Work Mode" not in df.columns: return []
    wm = _non_empty(df["Work Mode"]); 
    if wm.empty: return []
    return [{"work_mode": k, "roles": int(v)} for k, v in wm.value_counts().items()]


def salary_dashboard(df):
    if df is None or df.empty: return {"available": False}
    if "Salary Min" not in df.columns: return {"available": False, "note": "no salary data extracted"}
    sal_min = df["Salary Min"].apply(_num); sal_max = df["Salary Max"].apply(_num) if "Salary Max" in df.columns else sal_min
    known = (sal_min > 0) | (sal_max > 0)
    if not known.any(): return {"available": False, "note": "no salary ranges in listings; honest"}
    effective = sal_max.where(sal_max > 0, sal_min)[known]
    # bands
    bands = [
        ("<60k", 0, 60000), ("60-80k", 60000, 80000), ("80-100k", 80000, 100000),
        ("100-120k", 100000, 120000), ("120-150k", 120000, 150000), ("150k+", 150000, float("inf")),
    ]
    hist = [{"band": name, "roles": int(((effective >= lo) & (effective < hi)).sum())} for name, lo, hi in bands]
    return {
        "available": True, "known_count": int(known.sum()),
        "min": round(float(effective.min()),0), "max": round(float(effective.max()),0),
        "mean": round(float(effective.mean()),0), "median": round(float(effective.median()),0),
        "histogram": hist,
    }


def seniority_dashboard(df):
    if df is None or df.empty or "Seniority Level" not in df.columns: return []
    sl = _non_empty(df["Seniority Level"]); 
    if sl.empty: return []
    return [{"seniority": k, "roles": int(v)} for k, v in sl.value_counts().items()]


# ---------- Market trends + run history ----------

def market_trends(df, workspace=None, period="weeks", top_n=15) -> dict:
    """Title + skill + salary + location trends over weeks; new keyword
    emergence; honest insufficient historical data."""
    out = {"available": False, "note": "need historical snapshots + JD history; currently only current scan + run snapshots; no synthetic"}

    # current + snapshot-level trends
    snaps = _snapshots(workspace)
    trends = {
        "snapshot_trends": _score_trends(workspace, "weekly" if period == "weeks" else period, df),
        "snapshots_available": len(snaps),
    }

    if df is None or df.empty:
        out["current"] = {}; return {**out, **trends}

    matching = df  # don't restrict; trends across scan

    # Title trends in current scan + which titles are in matching
    title_counts = _non_empty(matching.get("Job Title", pd.Series(dtype="object"))).value_counts().head(top_n)
    title_trends = [{"title": k, "roles": int(v)} for k, v in title_counts.items()]

    skill_counts = []
    match_skills_col = matching.get("Match Skills", pd.Series(dtype="object")).astype(str)
    for cell in match_skills_col:
        if not cell or cell.lower() == "nan": continue
        skill_counts.extend(s.strip() for s in cell.split(",") if s.strip())
    top_skills = pd.Series(skill_counts).value_counts().head(top_n) if skill_counts else pd.Series(dtype="int")

    # new keyword emergence - can't show over-weeks without history; show
    # missing-vs-matched emergence honestly
    missing_col = matching.get("Missing Skills", pd.Series(dtype="object")).astype(str)
    missing_tokens = []
    for cell in missing_col:
        if not cell or cell.lower() == "nan": continue
        missing_tokens.extend(s.strip() for s in cell.split(",") if s.strip())
    emerging_or_gap = pd.Series(missing_tokens).value_counts().head(top_n) if missing_tokens else pd.Series(dtype="int")

    salary_trends = salary_dashboard(df)
    location_trends = location_dashboard(df, top_n)

    # Per-week posting trends
    posting_weekly = []
    if "Date Posted" in df.columns:
        dp = pd.to_datetime(df["Date Posted"], errors="coerce").dropna()
        if len(dp):
            weekly = dp.dt.to_period("W").value_counts().sort_index()
            weekly.index = weekly.index.astype(str)
            posting_weekly = [{"week": k, "roles": int(v)} for k, v in weekly.items()][-12:]

    return {
        **out,
        "available": bool(title_trends or len(top_skills) or location_trends or len(posting_weekly) or trends["snapshots_available"]),
        "title_trends": title_trends,
        "skill_trends": [{"skill": k, "roles": int(v)} for k, v in top_skills.items()],
        "keyword_gaps_emerging": [{"keyword": k, "roles": int(v)} for k, v in emerging_or_gap.items()],
        "salary_trends": salary_trends,
        "location_trends": location_trends,
        "posting_weekly": posting_weekly,
        **trends,
    }


def run_history(workspace) -> list[dict]:
    return _snapshots(workspace)


def compare_per_day(workspace, n=14) -> list[dict]:
    snaps = _snapshots(workspace)
    # take last snapshot per day
    by_day = {}
    for s in snaps:
        ts = s.get("timestamp","")[:10]
        if ts: by_day[ts] = s   # last per day
    rows = []
    for day in sorted(by_day)[-n:]:
        s = by_day[day]
        rows.append({k: s.get(k) for k in ["timestamp","total_roles","matching_roles","avg_match","avg_ats","apply_count","consider_count","skip_count","new_postings_7d"]})
    return rows


def compare_weekly(workspace, n=8) -> list[dict]:
    snaps = _snapshots(workspace); by_week = {}
    for s in snaps:
        ts = s.get("timestamp","")[:10]
        if not ts: continue
        try:
            d = date.fromisoformat(ts); week = d.strftime("%Y-W%W")
        except Exception: continue
        by_week[week] = s
    rows = []
    for week in sorted(by_week)[-n:]:
        s = by_week[week]
        rows.append({"week": week, "matching_roles": s.get("matching_roles"), "total_roles": s.get("total_roles"), "avg_match": s.get("avg_match"), "avg_ats": s.get("avg_ats")})
    return rows


def render_digest_markdown(d: dict) -> str:
    """Render digest dict to honest Markdown for export."""
    if not d.get("available"):
        return "# Digest\n\nNo data.\n"
    lines = [f"# {d['period'].title()} digest", f"Generated: {d['generated_at']}", ""]
    lines.append("## Pipeline health")
    ph = d.get("pipeline_health", {})
    for k in ["total_roles","matching","applied","interview","offer","rejected","new_last_7_days","closing_next_14_days","response_rate"]:
        lines.append(f"- **{k.replace('_',' ')}:** {ph.get(k, 'n/a')}")
    lines.append("\n## New matching")
    lines.append(f"{d['new_matching_count']} in period; total matching {d['matching_total']}.")
    for r in d.get("new_matching", [])[:10]:
        lines.append(f"- {_str(r.get('Job Title',''))[:60]} @ {_str(r.get('Company',''))[:30]} match={_num(r.get('Match Score',0)):.0f} ATS={_num(r.get('ATS Score',0)):.0f}")
    lines.append("\n## Closing soon")
    for r in d.get("closing_soon", [])[:10]:
        lines.append(f"- {_str(r.get('Date Closing',''))} - {_str(r.get('Job Title',''))[:55]} @ {_str(r.get('Company',''))[:30]}")
    lines.append("\n## Top companies")
    for r in d.get("top_companies", [])[:10]: lines.append(f"- {r['company']}: {r['roles']}")
    lines.append("\n## Top roles")
    for r in d.get("top_roles", [])[:10]: lines.append(f"- {r['role']}: {r['roles']}")
    lines.append("\n## Source quality")
    for r in d.get("source_quality", [])[:10]: lines.append(f"- {r['source']}: matching={r['matching']} applied={r['applied']} response={r['response_rate']}%")
    lines.append("\n## What changed")
    wc = d.get("what_changed", {})
    lines.append(json.dumps({k: wc.get(k) for k in ("matching_count_change","total_count_change","avg_match_change","avg_ats_change")}, indent=2))
    return "\n".join(lines)
