"""Refresh Match + ATS scores in applications.xlsx (+ scores.json) with the
current scorer, then rebuild the tracker (Freshness + Priority Scores recompute
and both canonical copies stay in sync via tracker.rebuild_workbook).

    python3 refresh_tracker_scores.py [--workspace DIR] [--dry-run]

Rows already Applied/Submitted keep their submitted scores untouched.
Rows without a captured JD text keep their stored scores (reported, never guessed).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ats_score as ats_mod  # noqa
import cv_prep  # noqa
import score as scoring  # noqa
import tracker as trk  # noqa
from openpyxl import load_workbook  # noqa

SKIP_STATUSES = {"applied", "submitted", "interview", "offer", "rejected"}


def _jd_texts_by_url(workspace: Path) -> dict:
    out = {}
    jd_dir = workspace / "jds"
    if jd_dir.is_dir():
        for p in sorted(jd_dir.glob("*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                continue
            url = str(data.get("url", "") or "").strip()
            text = str(data.get("text", "") or "")
            if url and text and url not in out:
                out[url] = text
    return out


def _master_text_for(role_title: str, match_skills: list, masters: list[Path], cache: dict) -> str:
    recommended = cv_prep.recommended_cv(role_title, match_skills)
    chosen = None
    for path in masters:
        if recommended.lower() in path.name.lower():
            chosen = path
            break
    if chosen is None:
        chosen = next((m for m in masters if m.suffix.lower() == ".docx"), masters[0] if masters else None)
    if chosen is None:
        return ""
    if chosen.name not in cache:
        cache[chosen.name] = cv_prep.read_cv_text(chosen)
    return cache[chosen.name]


def refresh(workspace: Path, dry_run: bool = False) -> dict:
    workspace = Path(workspace)
    profile = json.loads((workspace / "profile.json").read_text(encoding="utf-8"))
    jd_by_url = _jd_texts_by_url(workspace)
    masters = cv_prep.find_master_cvs(workspace)
    cache: dict = {}

    tracker_file = workspace / "applications.xlsx"
    wb = load_workbook(tracker_file)
    ws = wb["Applications"]
    headers = [c.value for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(headers) if h}

    updated = skipped_status = skipped_no_jd = unchanged = 0
    refreshed_by_url: dict = {}
    for row in ws.iter_rows(min_row=2):
        url = str(row[col["Job URL"] - 1].value or "").strip() if "Job URL" in col else ""
        if not url:
            continue
        status = str(row[col["Status"] - 1].value or "").strip().lower() if "Status" in col else ""
        if status in SKIP_STATUSES:
            skipped_status += 1
            continue
        text = jd_by_url.get(url, "")
        if not text:
            skipped_no_jd += 1
            continue
        title = str(row[col["Job Title"] - 1].value or "") if "Job Title" in col else ""
        company = str(row[col["Company"] - 1].value or "") if "Company" in col else ""
        location = str(row[col["Location"] - 1].value or "") if "Location" in col else ""
        result = scoring.score_job(profile, {"title": title, "company": company, "text": text, "location": location, "url": url})
        master_text = _master_text_for(title, result.get("matched_skills") or [], masters, cache)
        ats = ats_mod.ats_score(master_text, text, title, profile) if master_text else {}
        fit = result["fit_score"]
        ats_val = ats.get("ats_score", "")
        refreshed_by_url[url] = (fit, ats_val, result)
        old_fit = row[col["Match Score"] - 1].value if "Match Score" in col else None
        old_ats = row[col["ATS Score"] - 1].value if "ATS Score" in col else None

        def _changed(new, old):
            try:
                return new != "" and float(new) != float(old)
            except (TypeError, ValueError):
                return str(new) != str(old or "")

        if _changed(fit, old_fit) or _changed(ats_val, old_ats):
            updated += 1
            if not dry_run:
                if "Match Score" in col:
                    row[col["Match Score"] - 1].value = fit
                if "ATS Score" in col and ats_val != "":
                    row[col["ATS Score"] - 1].value = ats_val
        else:
            unchanged += 1

    if not dry_run:
        wb.save(tracker_file)
        # scores.json: update first entry per URL, drop later duplicates.
        scores_path = workspace / "scores.json"
        if scores_path.is_file():
            scores = json.loads(scores_path.read_text(encoding="utf-8"))
            seen = set()
            kept = []
            for entry in scores if isinstance(scores, list) else []:
                url = str(entry.get("jd", "") or "")
                if url in seen:
                    continue
                seen.add(url)
                if url in refreshed_by_url:
                    fit, ats_val, result = refreshed_by_url[url]
                    for key in ("fit_score", "band", "components", "matched_skills", "missing_skills",
                                "required_missing", "eligibility", "salary", "seniority", "flags",
                                "summary", "sections", "evidence", "salary_detail"):
                        if key in result:
                            entry[key] = result[key]
                    entry["fit_score"] = fit
                    if ats_val != "":
                        entry["ats_score"] = ats_val
                kept.append(entry)
            scores_path.write_text(json.dumps(kept, indent=2), encoding="utf-8")
        wb2 = load_workbook(tracker_file)
        trk.rebuild_workbook(wb2, tracker_file)  # Freshness + Priority + mirror sync

    return {"updated": updated, "unchanged": unchanged, "skipped_status": skipped_status,
            "skipped_no_jd": skipped_no_jd, "dry_run": dry_run}


def main(argv=None) -> int:
    default_ws = Path(__file__).resolve().parents[4] / "nz-job-hunt"
    ap = argparse.ArgumentParser(description="Refresh tracker Match/ATS scores with the current scorer.")
    ap.add_argument("--workspace", default=str(default_ws), help="folder holding applications.xlsx/profile.json/jds/")
    ap.add_argument("--dry-run", action="store_true", help="report changes without saving")
    args = ap.parse_args(argv)
    summary = refresh(Path(args.workspace), dry_run=args.dry_run)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
