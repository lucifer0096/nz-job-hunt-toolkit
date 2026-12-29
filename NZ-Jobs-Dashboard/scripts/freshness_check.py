#!/usr/bin/env python3
"""Data-freshness SLA check (Muse #20).

Scheduled syncs can be delayed or dropped, so the dashboard data can go
stale silently. This check fails loudly (exit 1) when either freshness
signal is older than the threshold (default 48 hours):

1. the latest ``Date Posted`` in the gold analyst parquet, and
2. the sync marker -- the newest ``fetched_time`` in the silver master
   parquet when present, otherwise the gold parquet's file mtime.

The output contains dates and row counts only -- no personal data.

Usage:
    python freshness_check.py [--gold PATH] [--silver PATH]
                              [--threshold-hours 48] [--now ISO]

Exit codes: 0 = fresh, 1 = stale (or unverifiable), 2 = unreadable inputs.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_GOLD = PROJECT_DIR / "data" / "gold" / "analyst_roles.parquet"
DEFAULT_SILVER = PROJECT_DIR / "data" / "silver" / "nz_master.parquet"


def _as_utc(series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", utc=True)


def evaluate(gold_df: pd.DataFrame, silver_fetched_max, gold_mtime,
             now: datetime, threshold_hours: float = 48.0) -> tuple[bool, list[str]]:
    """Return (fresh, messages). ``now`` must be timezone-aware UTC."""
    cutoff = now - timedelta(hours=threshold_hours)
    problems: list[str] = []

    latest_posted = None
    if gold_df is not None and "Date Posted" in gold_df.columns and len(gold_df):
        posted = _as_utc(gold_df["Date Posted"]).dropna()
        if len(posted):
            latest_posted = posted.max()
    if latest_posted is None:
        problems.append("latest Date Posted: MISSING (no parseable dates in gold parquet)")
    elif latest_posted < pd.Timestamp(cutoff):
        problems.append(
            f"latest Date Posted {latest_posted} is older than {threshold_hours:g}h "
            f"(cutoff {cutoff.strftime('%Y-%m-%d %H:%M UTC')})"
        )

    sync_marker = None
    if silver_fetched_max is not None and pd.notna(silver_fetched_max):
        sync_marker = pd.Timestamp(silver_fetched_max)
        if sync_marker.tzinfo is None:
            sync_marker = sync_marker.tz_localize("UTC")
    elif gold_mtime is not None:
        sync_marker = pd.Timestamp(gold_mtime, tz="UTC", unit="s")
    if sync_marker is None:
        problems.append("sync marker: MISSING (no fetched_time and no gold mtime)")
    elif sync_marker < pd.Timestamp(cutoff):
        problems.append(
            f"sync marker {sync_marker} is older than {threshold_hours:g}h "
            f"(cutoff {cutoff.strftime('%Y-%m-%d %H:%M UTC')})"
        )

    messages = []
    if latest_posted is not None:
        messages.append(f"latest Date Posted: {latest_posted}")
    if sync_marker is not None:
        messages.append(f"sync marker: {sync_marker}")
    messages.append(f"threshold: {threshold_hours:g}h (cutoff {cutoff.strftime('%Y-%m-%d %H:%M UTC')})")
    messages.extend(f"STALE: {p}" for p in problems)
    return (not problems), messages


def silver_fetched_max(silver_path: Path):
    if not silver_path.exists():
        return None
    df = pd.read_parquet(silver_path, columns=None)
    if "fetched_time" not in df.columns or len(df) == 0:
        return None
    fetched = _as_utc(df["fetched_time"]).dropna()
    return fetched.max() if len(fetched) else None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", default=str(DEFAULT_GOLD))
    parser.add_argument("--silver", default=str(DEFAULT_SILVER))
    parser.add_argument("--threshold-hours", type=float, default=48.0)
    parser.add_argument("--now", default=None, help="ISO timestamp override (testing)")
    args = parser.parse_args(argv)

    gold_path = Path(args.gold)
    silver_path = Path(args.silver)
    if not gold_path.exists():
        print(f"FRESHNESS CHECK FAILED: gold parquet not found at {gold_path}")
        return 2
    try:
        gold_df = pd.read_parquet(gold_path)
    except Exception as exc:  # noqa: BLE001 - report, do not crash obscurely
        print(f"FRESHNESS CHECK FAILED: cannot read gold parquet ({exc})")
        return 2

    now_ts = pd.Timestamp(args.now) if args.now else pd.Timestamp.now(tz="UTC")
    now = now_ts.tz_localize("UTC") if now_ts.tzinfo is None else now_ts.tz_convert("UTC")

    fresh, messages = evaluate(
        gold_df,
        silver_fetched_max(silver_path),
        gold_path.stat().st_mtime,
        now.to_pydatetime(),
        threshold_hours=args.threshold_hours,
    )
    for line in messages:
        print(line)
    if fresh:
        print(f"FRESHNESS OK: gold rows={len(gold_df)} within {args.threshold_hours:g}h SLA")
        return 0
    print("FRESHNESS CHECK FAILED: dashboard data is stale -- investigate the sync pipeline")
    return 1


if __name__ == "__main__":
    sys.exit(main())
