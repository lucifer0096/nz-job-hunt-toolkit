#!/usr/bin/env python3
"""Deterministic local job-hunt run: sync SEEK data, fetch new job ads, score them, update tracker.

    python3 daily_job_hunt.py --limit 5 --min-fit 60

Schedule it daily (GitHub Actions cron or cron) to keep the tracker current.
Privacy: profile.json, jds/, scores.json and applications.xlsx are local-only
and git-ignored in this public repo. Copy profile.example.json (in
nz-job-hunt/) to profile.json and fill in your own details locally; in CI,
provide the same JSON via the PROFILE_JSON Actions secret instead.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path.cwd()
PROJECT_DIR = REPO_ROOT / "NZ-Jobs-Dashboard"

# ---- Auto-detect layout: run from repo root OR from inside NZ-Jobs-Dashboard
if PROJECT_DIR.is_dir() and (PROJECT_DIR / "nz-job-hunt").is_dir():
    TOOLKIT = PROJECT_DIR
elif (REPO_ROOT / "nz-job-hunt").is_dir():
    TOOLKIT = REPO_ROOT
    PROJECT_DIR = REPO_ROOT
else:
    TOOLKIT = PROJECT_DIR if PROJECT_DIR.is_dir() else REPO_ROOT

if (TOOLKIT / "nz-job-hunt").is_dir():
    WORKSPACE = TOOLKIT / "nz-job-hunt"
else:
    WORKSPACE = REPO_ROOT

SCRIPTS = TOOLKIT / ".opencode" / "skills" / "nz-job-hunt" / "scripts"

PROFILE = WORKSPACE / "profile.json"
if not PROFILE.exists() and (REPO_ROOT / "profile.json").exists():
    PROFILE = REPO_ROOT / "profile.json"

GOLD = TOOLKIT / "data" / "gold" / "analyst_roles.parquet"
if not GOLD.exists():
    for cand in [REPO_ROOT / "data" / "gold" / "analyst_roles.parquet",
                 REPO_ROOT / "NZ-Jobs-Dashboard" / "data" / "gold" / "analyst_roles.parquet",
                 REPO_ROOT / "analyst_roles.parquet"]:
        if cand.exists():
            GOLD = cand; break

JDS = WORKSPACE / "jds"
SCORES = WORKSPACE / "scores.json"
TRACKER = WORKSPACE / "applications.xlsx"

if not (SCRIPTS / "fetch_jd.py").exists() or not (SCRIPTS / "tracker.py").exists():
    # try common locations
    for base in [REPO_ROOT, REPO_ROOT / "NZ-Jobs-Dashboard", REPO_ROOT.parent / "NZ-Jobs-Dashboard", Path("/mnt/e/NZ-Jobs-Dashboard"), Path("/mnt/e/data-portfolio/NZ-Jobs-Dashboard")]:
        cand_scripts = base / ".opencode" / "skills" / "nz-job-hunt" / "scripts"
        if (cand_scripts / "fetch_jd.py").exists() and (cand_scripts / "tracker.py").exists():
            SCRIPTS = cand_scripts; break
        alt = base / "scripts"
        if (alt / "fetch_jd.py").exists() and (alt / "tracker.py").exists():
            SCRIPTS = alt; break

if not (SCRIPTS / "fetch_jd.py").exists():
    print(f"scripts not found at {SCRIPTS}; cannot run scoring.")
    sys.exit(1)

def job_key(value) -> str:
    s = str(value or "").strip()
    m = __import__("re").search(r"/job/(\d+)", s)
    return m.group(1) if m else s.lower()

def run(cmd):
    print(f"$ {' '.join(str(c) for c in cmd)}")
    return subprocess.run([str(c) for c in cmd], cwd=str(WORKSPACE)).returncode

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=9999, help="max new job ads to fetch per run (unlimited if higher than available)")
    ap.add_argument("--min-fit", type=float, default=60.0, help="minimum fit score to add to the tracker")
    ap.add_argument("--skip-sync", action="store_true", help="do not re-run the SEEK sync first")
    ap.add_argument("--weeks-back", type=int, default=4, help="scan jobs posted in previous N weeks (default: 4)")
    args = ap.parse_args(argv)

    if not PROFILE.exists():
        print(f"profile.json missing at {PROFILE}; add it to run the daily hunt.")
        return 1

    if not args.skip_sync:
        # sync_nz_jobs.py lives in NZ-Jobs-Dashboard/scripts (not .opencode skills)
        sync_script = None
        for cand in [
            TOOLKIT / "scripts" / "sync_nz_jobs.py",
            SCRIPTS / "sync_nz_jobs.py",
            REPO_ROOT / "NZ-Jobs-Dashboard" / "scripts" / "sync_nz_jobs.py",
            REPO_ROOT / "scripts" / "sync_nz_jobs.py",
        ]:
            if Path(cand).exists():
                sync_script = cand; break
        if sync_script is None:
            print("sync_nz_jobs.py not found; skipping sync; using existing dataset.")
        elif run([sys.executable, str(sync_script)]) != 0:
            print("Sync failed; continuing with existing dataset.")

    if not GOLD.exists():
        print(f"Gold dataset missing at {GOLD}.")
        return 1

    df = pd.read_parquet(GOLD)
    if "Application Link" not in df.columns:
        print("Application Link column missing; cannot fetch ads.")
        return 1
    
    # Scan jobs posted in the previous N weeks (default 4)
    if "Date Posted" in df.columns:
        df["Date Posted"] = pd.to_datetime(df["Date Posted"], errors="coerce")
        weeks_back = getattr(args, "weeks_back", 4) or 4
        cutoff_date = pd.Timestamp.now() - pd.Timedelta(weeks=weeks_back)
        df = df[df["Date Posted"].isna() | (df["Date Posted"] >= cutoff_date)]
        print(f"Filtered to jobs posted in last {weeks_back} weeks: {len(df)} remaining")
    
    df = df.sort_values("Date Posted", ascending=False, na_position="last")

    known = set()
    if SCORES.exists():
        try:
            data = json.loads(SCORES.read_text(encoding="utf-8"))
            items = data if isinstance(data, list) else [data]
            known = {s.split("/")[-1] for item in items if isinstance(item, dict) for s in [item.get("jd")] if s}
        except Exception:
            known = set()

    new_links = []
    seen = set()
    for link in df["Application Link"].astype(str):
        link = link.strip()
        key = job_key(link)
        if not link or key in known or key in seen:
            continue
        seen.add(key)
        new_links.append(link)
    new_links = new_links[: args.limit]

    if new_links:
        JDS.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, str(SCRIPTS / "fetch_jd.py"), "--out-dir", JDS, "--url", *new_links]
        run(cmd)
    else:
        print("No new job ads to fetch.")

    if not JDS.exists() or not any(JDS.iterdir()):
        print("No job ads on disk; skipping scoring.")
        return 0

    # Fail honestly: a broken score/tracker step must NOT report success
    # (silent continuation once hid a missing-openpyxl failure in CI).
    if run([sys.executable, str(SCRIPTS / "score.py"), "--profile", str(PROFILE), "--jd", JDS, "--out", SCORES, "--min", "0"]) != 0:
        print("ERROR: scoring step failed; scores.json may be stale. Failing run.", file=sys.stderr)
        return 1
    if run([sys.executable, str(SCRIPTS / "tracker.py"), "--workspace", str(WORKSPACE), "import-scores", SCORES, "--min", str(args.min_fit)]) != 0:
        print("ERROR: tracker import step failed; tracker may be stale. Failing run.", file=sys.stderr)
        return 1

    print("Daily job-hunt run complete.")
    print(f"  JDs on disk: {len(list(JDS.glob('*.txt'))) + len(list(JDS.glob('*.json')))}")
    print(f"  Scores: {SCORES}")
    print(f"  Tracker: {TRACKER}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
