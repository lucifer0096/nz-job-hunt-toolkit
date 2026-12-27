#!/usr/bin/env python3
"""Publish privacy-safe aggregate application funnel stats (issue #8).

Reads the local personal tracker (never committed) and writes committed
aggregate JSON containing counts/rates by fit-score band only. No company
names, job titles, URLs, notes, exact dates, salaries or locations leave the
script. Bands with fewer than --min-band applications (default 5) are merged
into an adjacent band so no small cell is published; if the whole sample is
below the threshold, rates and the band table are suppressed.

Refresh with one command (from the repo root):
    python3 NZ-Jobs-Dashboard/scripts/publish_funnel_stats.py

It rewrites NZ-Jobs-Dashboard/data/funnel_stats.json and the table between
the FUNNEL_STATS markers in README.md.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = PROJECT_DIR.parent
DEFAULT_TRACKER = PROJECT_DIR / "nz-job-hunt" / "applications.xlsx"
DEFAULT_OUT = PROJECT_DIR / "data" / "funnel_stats.json"
DEFAULT_README = REPO_DIR / "README.md"

BAND_ORDER = ["85-100", "75-84", "60-74", "<60", "Unknown"]
START_MARKER = "<!-- FUNNEL_STATS:START -->"
END_MARKER = "<!-- FUNNEL_STATS:END -->"

APPLIED_STATUSES = {
    "applied", "submitted", "interview", "interviews", "interviewing",
    "offer", "offered", "hired", "rejected", "unsuccessful", "declined",
    "withdrawn",
}
INTERVIEW_STATUSES = {"interview", "interviews", "interviewing", "offer", "offered", "hired"}
OFFER_STATUSES = {"offer", "offered", "hired"}
RESPONSE_STATUSES = INTERVIEW_STATUSES | OFFER_STATUSES | {"rejected", "unsuccessful"}

_RESPONSE_PATTERNS = [
    re.compile(r"\b(?:recruiter|employer|company|hiring manager)\s+(?:replied|responded|contacted|got back)\b", re.I),
    re.compile(r"\b(?:phone|video|panel|in[- ]person|on[- ]site|first|second|final|technical)\s+interview\b", re.I),
    re.compile(r"\binterview\s+(?:invite|invited|scheduled|confirmed|completed|date|on|happened)\b", re.I),
    re.compile(r"\binvited to\s+(?:an?\s+)?interview\b|\bshortlisted for\s+(?:an?\s+)?interview\b", re.I),
    re.compile(r"\b(?:rejection|rejected|unsuccessful|not successful|application declined)\b", re.I),
    re.compile(r"\b(?:job\s+)?offer\s+(?:received|made|accepted|declined|sent)\b|\bjob offer\b", re.I),
]
_INTERVIEW_PATTERNS = [
    re.compile(r"\b(?:phone|video|panel|in[- ]person|on[- ]site|first|second|final|technical)\s+interview\b", re.I),
    re.compile(r"\binterview\s+(?:invite|invited|scheduled|confirmed|completed|date|on|happened)\b", re.I),
    re.compile(r"\binvited to\s+(?:an?\s+)?interview\b|\bshortlisted for\s+(?:an?\s+)?interview\b", re.I),
]
_OFFER_PATTERNS = [
    re.compile(r"\b(?:job\s+)?offer\s+(?:received|made|accepted|declined|sent)\b|\bjob offer\b", re.I),
]


def _clean(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value != value:
        return ""
    return str(value).strip()


def _num(value) -> float | None:
    try:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        f = float(value)
        return None if f != f else f
    except (TypeError, ValueError):
        return None


def _month(value) -> str:
    if value is None or value == "":
        return ""
    try:
        if hasattr(value, "year") and hasattr(value, "month"):
            return f"{int(value.year):04d}-{int(value.month):02d}"
    except Exception:
        pass
    s = str(value).strip()
    if not s:
        return ""
    m = re.search(r"(\d{4})[-/](\d{1,2})", s)
    if m:
        try:
            mon = int(m.group(2))
            if 1 <= mon <= 12:
                return f"{int(m.group(1)):04d}-{mon:02d}"
        except ValueError:
            pass
    return ""


def _fit_band(score: float | None) -> str:
    if score is None:
        return "Unknown"
    if score >= 85:
        return "85-100"
    if score >= 75:
        return "75-84"
    if score >= 60:
        return "60-74"
    return "<60"


def _has_any(patterns, text: str) -> bool:
    return any(p.search(text or "") for p in patterns)


def classify_row(row: dict) -> dict:
    """Classify one tracker row using status + conservative notes text."""
    status = _clean(row.get("Status")).lower()
    notes = _clean(row.get("Notes"))
    applied = status in APPLIED_STATUSES
    if not applied:
        return {"applied": False, "response": False, "interview": False, "offer": False}
    response = status in RESPONSE_STATUSES or _has_any(_RESPONSE_PATTERNS, notes)
    interview = status in INTERVIEW_STATUSES or _has_any(_INTERVIEW_PATTERNS, notes)
    offer = status in OFFER_STATUSES or _has_any(_OFFER_PATTERNS, notes)
    if offer:
        interview = True
        response = True
    if interview:
        response = True
    return {"applied": True, "response": bool(response), "interview": bool(interview), "offer": bool(offer)}


def read_tracker_rows(tracker_path: Path) -> list[dict]:
    from openpyxl import load_workbook

    wb = load_workbook(str(tracker_path), read_only=True, data_only=True)
    try:
        ws = wb["Applications"] if "Applications" in wb.sheetnames else wb[wb.sheetnames[0]]
        rows = ws.iter_rows(values_only=True)
        try:
            header = [str(x or "").strip() for x in next(rows)]
        except StopIteration:
            return []
        out = []
        for values in rows:
            if not any(v not in (None, "") for v in values):
                continue
            out.append(dict(zip(header, values)))
        return out
    finally:
        wb.close()


def _new_stats() -> dict:
    return {"applications": 0, "responses": 0, "interviews": 0, "offers": 0}


def _add_stats(target: dict, row: dict) -> None:
    target["applications"] += 1
    target["responses"] += int(row["response"])
    target["interviews"] += int(row["interview"])
    target["offers"] += int(row["offer"])


def _rates(stats: dict, suppressed: bool = False) -> dict:
    n = stats["applications"]
    if suppressed or n <= 0:
        return {
            "response_rate_percent": None,
            "interview_rate_percent": None,
            "offer_rate_percent": None,
            "rates_suppressed": True,
        }
    return {
        "response_rate_percent": round(100.0 * stats["responses"] / n, 1),
        "interview_rate_percent": round(100.0 * stats["interviews"] / n, 1),
        "offer_rate_percent": round(100.0 * stats["offers"] / n, 1),
        "rates_suppressed": False,
    }


def compute_funnel_stats(rows: list[dict], min_band: int = 5) -> dict:
    """Aggregate rows into privacy-safe band counts/rates (counts only)."""
    min_band = max(2, int(min_band or 5))
    overall = _new_stats()
    raw = {band: _new_stats() for band in BAND_ORDER}
    months: set[str] = set()

    for row in rows or []:
        if not isinstance(row, dict):
            continue
        outcome = classify_row(row)
        if not outcome["applied"]:
            continue
        band = _fit_band(_num(row.get("Match Score")))
        _add_stats(overall, outcome)
        _add_stats(raw[band], outcome)
        month = _month(row.get("Date"))
        if month:
            months.add(month)

    total = overall["applications"]
    sample_suppressed = total < min_band

    # Build active band rows, merging small bands into adjacent larger bands.
    active = [
        {"band": band, "raw": raw[band], "merged_small_bands": []}
        for band in BAND_ORDER
        if raw[band]["applications"] > 0
    ]
    if sample_suppressed:
        active_out: list[dict] = []
    else:
        # Merge smallest band first into an adjacent larger band; prefer an
        # adjacent band that already meets the minimum, otherwise the larger neighbour.
        while len(active) > 1 and any(item["raw"]["applications"] < min_band for item in active):
            small_idx = min(
                (i for i, item in enumerate(active) if item["raw"]["applications"] < min_band),
                key=lambda i: active[i]["raw"]["applications"],
            )
            small = active[small_idx]
            neighbours = []
            if small_idx > 0:
                neighbours.append(active[small_idx - 1])
            if small_idx + 1 < len(active):
                neighbours.append(active[small_idx + 1])
            target = max(neighbours, key=lambda item: item["raw"]["applications"])
            target["raw"]["applications"] += small["raw"]["applications"]
            target["raw"]["responses"] += small["raw"]["responses"]
            target["raw"]["interviews"] += small["raw"]["interviews"]
            target["raw"]["offers"] += small["raw"]["offers"]
            target["merged_small_bands"].append(small["band"])
            target["merged_small_bands"].extend(small.get("merged_small_bands", []))
            active.pop(small_idx)
        # If only one band remains and still below min_band, total was < min_band
        # unless min_band > total; sample_suppressed already covers total < min_band.
        active_out = []
        for item in sorted(active, key=lambda it: BAND_ORDER.index(it["band"])):
            stats = item["raw"]
            row = {
                "band": item["band"],
                "applications": stats["applications"],
                "responses": stats["responses"],
                "interviews": stats["interviews"],
                "offers": stats["offers"],
                "merged_small_bands": item.get("merged_small_bands", []),
                "rates_suppressed": stats["applications"] < min_band,
            }
            row.update(_rates(stats, suppressed=row["rates_suppressed"]))
            active_out.append(row)

    overall_out = {
        "applications": total,
        **{k: overall[k] for k in ("responses", "interviews", "offers")},
        **_rates(overall, suppressed=sample_suppressed),
    }
    month_list = sorted(m for m in months if m)
    if len(month_list) >= 2:
        month_range = f"{month_list[0]} to {month_list[-1]}"
    elif month_list:
        month_range = month_list[0]
    else:
        month_range = "unknown"

    stats = {
        "schema": "aggregate-funnel-v1",
        "generated_from": "local applications.xlsx (local-only; never committed or published)",
        "aggregate_only": True,
        "min_cell_size": min_band,
        "sample_size": total,
        "sample_suppressed": sample_suppressed,
        "date_range_months": month_range,
        "band_definition": "Application Match Score bands: 85-100, 75-84, 60-74, <60, Unknown",
        "outcome_definition": (
            "Applied rows = tracker Status in applied/submitted/interview/offer/rejected/etc. "
            "Response/interview/offer flags come from the Status column or explicit wording in Notes "
            "(for example 'interview invite', 'rejected', 'offer received')."
        ),
        "suppression_rule": (
            f"Fit-score bands with fewer than {min_band} applications are merged into an adjacent band; "
            f"if the total applied sample is below {min_band}, all rates and band rows are suppressed. "
            "No company names, job titles, URLs, locations, salaries, notes or exact dates are included."
        ),
        "privacy": {
            "counts_and_rates_only": True,
            "companies_included": False,
            "titles_included": False,
            "urls_included": False,
            "notes_included": False,
            "exact_dates_included": False,
            "date_granularity": "month",
            "small_cell_suppression": f"merge or suppress below n={min_band}",
            "published_artifact": "NZ-Jobs-Dashboard/data/funnel_stats.json and the README aggregate table",
        },
        "overall": overall_out,
        "by_fit_band": active_out,
        "caveats": [
            "Small local sample from one person's job search; not representative of the NZ job market or any employer.",
            "Counts reflect what is recorded in the local tracker; an employer response that was not logged is not counted.",
            "A zero response rate here means no responses are recorded yet in this tracker, not that no responses exist.",
            "Fit scores are the toolkit's own rule-based estimates, not employer/ATS outcomes.",
            "This table is descriptive only; it cannot establish causation or predict outcomes.",
            "The source tracker contains personal data and is never committed; only this aggregate summary is published.",
        ],
        "refresh_command": "python3 NZ-Jobs-Dashboard/scripts/publish_funnel_stats.py",
    }
    return stats


def render_markdown_table(stats: dict) -> str:
    lines = [
        f"**Sample size:** {stats['sample_size']} submitted application(s) | "
        f"**Date range (month granularity):** {stats['date_range_months']} | "
        f"**Minimum cell size:** {stats['min_cell_size']}",
        "",
        "| Fit-score band | Applications | Responses | Interviews | Offers | Response rate | Interview rate |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    if stats.get("sample_suppressed"):
        lines.append("| Suppressed (sample below minimum cell size) | - | - | - | - | - | - |")
    else:
        for row in stats.get("by_fit_band", []):
            merged = ""
            if row.get("merged_small_bands"):
                merged = " (includes merged smaller band(s))"
            rr = row.get("response_rate_percent")
            ir = row.get("interview_rate_percent")
            lines.append(
                f"| {row['band']}{merged} | {row['applications']} | {row['responses']} | "
                f"{row['interviews']} | {row['offers']} | "
                f"{rr:.1f}% | {ir:.1f}% |" if rr is not None and ir is not None else
                f"| {row['band']}{merged} | {row['applications']} | {row['responses']} | "
                f"{row['interviews']} | {row['offers']} | suppressed | suppressed |"
            )
    overall = stats["overall"]
    orr = overall.get("response_rate_percent")
    oir = overall.get("interview_rate_percent")
    lines.append(
        f"| **All applied (overall)** | **{overall['applications']}** | **{overall['responses']}** | "
        f"**{overall['interviews']}** | **{overall['offers']}** | "
        f"**{orr:.1f}%** | **{oir:.1f}%** |" if orr is not None and oir is not None else
        f"| **All applied (overall)** | **{overall['applications']}** | **{overall['responses']}** | "
        f"**{overall['interviews']}** | **{overall['offers']}** | **suppressed** | **suppressed** |"
    )
    lines.append("")
    lines.append("Caveats: " + " ".join(f"{i + 1}. {c}" for i, c in enumerate(stats.get("caveats", []))))
    lines.append("")
    lines.append(
        "Refresh: `python3 NZ-Jobs-Dashboard/scripts/publish_funnel_stats.py` "
        "(reads the local-only tracker, rewrites `NZ-Jobs-Dashboard/data/funnel_stats.json` and this table). "
        "Suppression: " + stats.get("suppression_rule", "")
    )
    return "\n".join(lines)


def update_readme_stats(readme_path: Path, stats: dict) -> bool:
    p = Path(readme_path)
    if not p.exists():
        return False
    text = p.read_text(encoding="utf-8")
    start = text.find(START_MARKER)
    end = text.find(END_MARKER)
    if start < 0 or end < 0 or end < start:
        return False
    block = START_MARKER + "\n" + render_markdown_table(stats) + "\n" + END_MARKER
    new_text = text[:start] + block + text[end + len(END_MARKER):]
    p.write_text(new_text, encoding="utf-8")
    return True


def publish(
    tracker_path: Path | str = DEFAULT_TRACKER,
    out_path: Path | str = DEFAULT_OUT,
    readme_path: Path | str | None = DEFAULT_README,
    min_band: int = 5,
) -> dict:
    tracker_path = Path(tracker_path)
    if not tracker_path.exists():
        raise FileNotFoundError(f"tracker not found: {tracker_path}")
    rows = read_tracker_rows(tracker_path)
    stats = compute_funnel_stats(rows, min_band=min_band)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    readme_updated = False
    if readme_path:
        readme_updated = update_readme_stats(Path(readme_path), stats)
    return {"stats_path": str(out_path), "readme_updated": readme_updated, "stats": stats}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Publish privacy-safe aggregate funnel stats (issue #8)")
    parser.add_argument("--tracker", default=str(DEFAULT_TRACKER), help="local applications.xlsx (never committed)")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="aggregate JSON output path")
    parser.add_argument("--readme", default=str(DEFAULT_README), help="README to update between FUNNEL_STATS markers")
    parser.add_argument("--no-readme", action="store_true", help="write JSON only; do not touch README")
    parser.add_argument("--min-band", type=int, default=5, help="minimum cell size; smaller bands merge/suppress (default 5)")
    args = parser.parse_args(argv)
    try:
        result = publish(
            tracker_path=args.tracker,
            out_path=args.out,
            readme_path=None if args.no_readme else args.readme,
            min_band=args.min_band,
        )
    except Exception as exc:
        print(f"publish_funnel_stats failed: {exc}", file=sys.stderr)
        return 1
    stats = result["stats"]
    print(
        f"Wrote {result['stats_path']}: sample={stats['sample_size']}, "
        f"months={stats['date_range_months']}, bands={len(stats['by_fit_band'])}, "
        f"readme_updated={result['readme_updated']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
