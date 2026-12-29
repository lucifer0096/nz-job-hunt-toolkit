import json
import os
import re
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlencode

import pandas as pd

if TYPE_CHECKING:
    from huggingface_hub import HfFileSystem

BUCKET_PREFIX = "buckets/Invicto69/Jobs-Dataset-bucket"
CHANGES_DIR = f"{BUCKET_PREFIX}/data/minimal/changes"

# Anchor to this script's location (NZ-Jobs-Dashboard/scripts/) so outputs
# land in the project data/ dir regardless of the caller's cwd. (Previously
# relative "NZ-Jobs-Dashboard" broke when daily_job_hunt.py ran this script
# with cwd=nz-job-hunt/, writing to a nested nz-job-hunt/NZ-Jobs-Dashboard/.)
PROJECT_DIR = Path(__file__).resolve().parent.parent
BASE_DIR = PROJECT_DIR / "data"

SEEK_BASE_URL = "https://www.seek.co.nz/api/jobsearch/v5/search"

from browser_sources import classify_work_setup
from job_taxonomy import (
    SEARCH_KEYWORDS,
    classify_job_group,
)

SEEK_KEYWORDS = SEARCH_KEYWORDS
SEEK_PAGESIZE = 50
SEEK_MAX_PAGES_PER_KEYWORD = 3
SEEK_TIMEOUT_SECONDS = 30.0

LOCAL_CHANGE_CACHE = BASE_DIR / "raw" / "changes"
RAW_NZ_DIR = BASE_DIR / "raw" / "nz_jobs"
SILVER_DIR = BASE_DIR / "silver"
GOLD_DIR = BASE_DIR / "gold"

MASTER_PATH = SILVER_DIR / "nz_master.parquet"
ANALYST_PATH = GOLD_DIR / "analyst_roles.parquet"

MASTER_XLSX_PATH = BASE_DIR / "nz_master.xlsx"
ANALYST_XLSX_PATH = BASE_DIR / "analyst_roles.xlsx"

START_FROM = pd.Timestamp("2026-05-28").date()

KEEP_COLS = [
    "id",
    "job_id",
    "company_id",
    "title",
    "department",
    "employment_type",
    "workplace_type",
    "country",
    "is_remote",
    "posted_at",
    "apply_url",
    "fetched_time",
    "status",
    "close_time",
]

for folder in [LOCAL_CHANGE_CACHE, RAW_NZ_DIR, SILVER_DIR, GOLD_DIR]:
    folder.mkdir(parents=True, exist_ok=True)


def col_or_default(df: pd.DataFrame, col_name: str, default="") -> pd.Series:
    if col_name in df.columns:
        return df[col_name]
    return pd.Series([default] * len(df), index=df.index)


def normalize_text(value) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip()


def extract_date_from_filename(name: str):
    stem = Path(name).stem

    patterns = [
        (r"(\d{4}-\d{2}-\d{2})", "%Y-%m-%d"),
        (r"(\d{2}-\d{2}-\d{4})", "%d-%m-%Y"),
        (r"(\d{4}_\d{2}_\d{2})", "%Y_%m_%d"),
        (r"(\d{2}_\d{2}_\d{4})", "%d_%m_%Y"),
    ]

    for pattern, fmt in patterns:
        match = re.search(pattern, stem)
        if match:
            try:
                return datetime.strptime(match.group(1), fmt).date()
            except ValueError:
                pass

    return None


def fetch_seek_jobs(keyword: str, page: int = 1, pagesize: int = SEEK_PAGESIZE, timeout: float = SEEK_TIMEOUT_SECONDS) -> list[dict]:
    """Pull one page of job ads from the public SEEK NZ job search API."""
    params = urlencode({
        "siteKey": "NZ-Main",
        "keywords": keyword,
        "where": "All New Zealand",
        "page": page,
        "pagesize": pagesize,
    })
    url = f"{SEEK_BASE_URL}?{params}"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-NZ,en;q=0.9",
        },
        method="GET",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))

    jobs: list[dict] = []
    if isinstance(payload, dict):
        jobs = [j for j in (payload.get("data") or []) if isinstance(j, dict)]
    elif isinstance(payload, list):
        jobs = [j for j in payload if isinstance(j, dict)]
    return jobs


def seek_jobs_dataframe(jobs: list[dict]) -> "pd.DataFrame":
    columns = [
        "id",
        "job_id",
        "company_id",
        "company",
        "source",
        "title",
        "department",
        "employment_type",
        "workplace_type",
        "country",
        "is_remote",
        "posted_at",
        "apply_url",
        "fetched_time",
        "status",
        "close_time",
    ]
    rows = []
    for job in jobs:
        sol = job.get("solMetadata") or {}
        job_id = str(sol.get("jobId") or job.get("id") or "")
        if not job_id:
            continue
        title = str(job.get("title") or "")
        if not title:
            continue
        company = str((job.get("employer") or {}).get("name") or job.get("companyName") or "")
        locations = job.get("locations") or []
        labels = [str(loc.get("label") or "") for loc in locations if isinstance(loc, dict)]
        clean_labels = [label.strip() for label in labels if str(label).strip()]
        location = ", ".join(clean_labels) if clean_labels else "New Zealand"
        is_remote = any("remote" in label.lower() for label in clean_labels)
        department = ""
        for entry in job.get("classifications") or []:
            sub = entry.get("subclassification") or {}
            if sub.get("description"):
                department = str(sub["description"])
                break
        rows.append({
            "id": job_id,
            "job_id": job_id,
            "company_id": (job.get("employer") or {}).get("id") or None,
            "company": str((job.get("employer") or {}).get("name") or job.get("companyName") or ""),
            "source": "seek",
            "title": title,
            "department": department,
            "employment_type": "Full-time",
            "workplace_type": "Remote" if is_remote else "",
            "country": "New Zealand",
            "is_remote": 1 if is_remote else 0,
            "posted_at": str(job.get("listingDate") or ""),
            "apply_url": f"https://www.seek.co.nz/job/{job_id}",
            "fetched_time": pd.Timestamp.now("UTC"),
            "status": "Active",
            "close_time": pd.NaT,
        })

    df = pd.DataFrame(rows, columns=columns)
    if df.empty:
        return df
    df = df[df["posted_at"].notna() & df["title"].astype(str).str.len().gt(0)].copy()
    return df


def fetch_seek_dataframe() -> "pd.DataFrame":
    frames = []
    for keyword in SEEK_KEYWORDS:
        page = 1
        while True:
            jobs = fetch_seek_jobs(keyword, page=page)
            if not jobs:
                break
            frame = seek_jobs_dataframe(jobs)
            if frame.empty:
                break
            frames.append(frame)
            if len(jobs) < SEEK_PAGESIZE:
                break
            page += 1

    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    if "id" in df.columns:
        df = df.drop_duplicates(subset=["id"], keep="first")
    return df.sort_values("posted_at", ascending=False, na_position="last").reset_index(drop=True)


def list_remote_change_files(fs: "HfFileSystem"):
    files = sorted(fs.glob(f"{CHANGES_DIR}/*.parquet"))

    filtered = []
    for file_path in files:
        file_date = extract_date_from_filename(Path(file_path).name)
        if file_date is not None and file_date >= START_FROM:
            filtered.append(file_path)

    return filtered


def download_remote_files(fs: "HfFileSystem", remote_files):
    local_files = []

    for remote_file in remote_files:
        local_path = LOCAL_CHANGE_CACHE / Path(remote_file).name

        if not local_path.exists():
            with fs.open(remote_file, "rb") as src, open(local_path, "wb") as dst:
                dst.write(src.read())

        local_files.append(local_path)

    return local_files


def local_files_from_start():
    files = list(LOCAL_CHANGE_CACHE.glob("*.parquet"))

    filtered = []
    for file_path in files:
        file_date = extract_date_from_filename(file_path.name)
        if file_date is not None and file_date >= START_FROM:
            filtered.append((file_date, file_path))

    filtered.sort(key=lambda x: x[0])
    return [path for _, path in filtered]


def read_nz_subset(file_path: Path) -> pd.DataFrame:
    df = pd.read_parquet(file_path)
    existing_cols = [c for c in KEEP_COLS if c in df.columns]
    if not existing_cols:
        return pd.DataFrame(columns=KEEP_COLS)

    out = df[existing_cols].copy()

    if "country" in out.columns:
        country_mask = (
            out["country"]
            .fillna("")
            .astype(str)
            .str.contains(r"New Zealand|^NZ$", case=False, regex=True)
        )
        out = out[country_mask].copy()

    return out


def prepare_datetime_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in ["posted_at", "fetched_time", "close_time"]:
        if col in out.columns:
            dt = pd.to_datetime(out[col], utc=True, errors="coerce")
            out[col] = dt.dt.tz_convert("Pacific/Auckland").dt.tz_localize(None)
    return out


def standardize_job_group(title: str) -> str:
    """Map a job title to a Job Group label, or '' when the role is off-target."""
    return classify_job_group(title)


def standardize_job_type(value: str) -> str:
    v = normalize_text(value).lower()
    if not v:
        return "Not specified"
    if "fixed" in v:
        return "Fixed-term"
    if "contract" in v:
        return "Contract"
    if "casual" in v:
        return "Casual"
    if "part" in v:
        return "Part-time"
    if "full" in v or "permanent" in v:
        return "Full-time"
    return normalize_text(value).title()


def standardize_work_setup(value: str) -> str:
    v = normalize_text(value).lower()
    if v in {"onsite", "on-site", "on site"}:
        return "On-site"
    if v == "hybrid":
        return "Hybrid"
    if v == "remote":
        return "Remote"
    if v in {"tbc", "", "na", "n/a", "unknown"}:
        return "Unknown"
    return normalize_text(value).title()


def standardize_remote(remote_value, work_setup: str) -> str:
    setup = normalize_text(work_setup)
    v = normalize_text(remote_value).lower()

    if setup == "Remote":
        return "Yes"
    if v in {"true", "1", "yes"}:
        return "Yes"
    if v in {"false", "0", "no"}:
        return "No"
    if setup in {"On-site", "Hybrid"}:
        return "No"
    return "Unknown"


def standardize_status(value: str) -> str:
    v = normalize_text(value).lower()
    if v == "active":
        return "Active"
    if v == "closed":
        return "Closed"
    return "Unknown"


def _load_dedupe_jobs():
    """Load the skill-side cross-board dedupe (discovery.dedupe_jobs) the
    same way the dashboard does (importlib from its known path). Returns
    None when unavailable so ingest falls back to a plain drop_duplicates."""
    import importlib.util

    path = PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts" / "discovery.py"
    if not path.exists():
        return None
    try:
        spec = importlib.util.spec_from_file_location("_discovery_ingest", str(path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        return getattr(mod, "dedupe_jobs", None)
    except Exception:  # noqa: BLE001 - ingest must never fail because dedupe is unavailable
        return None


def dedupe_cross_board(df: pd.DataFrame) -> pd.DataFrame:
    """Collapse cross-board repeats at ingest, preserving Duplicate
    Sources/Count (discovery.dedupe_jobs). Falls back to the previous
    title+URL drop_duplicates when the dedupe helper cannot be loaded --
    ingest must never fail because dedupe is unavailable."""
    dedupe_jobs = _load_dedupe_jobs()
    if dedupe_jobs is None:
        return df.drop_duplicates(subset=["Job Title", "Application Link"], keep="first").reset_index(drop=True)
    out = dedupe_jobs(
        df,
        url_col="Application Link",
        title_col="Job Title",
        company_col="Company",
    )
    return out if out is not None and not out.empty else df


def jd_records_by_url(jds_dir) -> dict:
    """Map normalised apply URL -> JD record (fetch_jd JSON files).

    Empty when the JD store is absent (e.g. in CI, where jds/ is not
    committed) -- enrichment then simply does not happen, honestly.
    """
    out: dict = {}
    jd_dir = Path(jds_dir)
    if not jd_dir.is_dir():
        return out
    for p in jd_dir.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        except (OSError, ValueError):
            continue
        key = str(data.get("url", "") or "").strip().lower().rstrip("/")
        if key and key not in out:
            out[key] = data
    return out


def build_analyst_roles(df: pd.DataFrame, jd_records: dict | None = None) -> pd.DataFrame:
    out = df.copy()

    out["Job Group"] = col_or_default(out, "title").fillna("").astype(str).apply(standardize_job_group)
    out = out[out["Job Group"] != ""].copy()

    out["Company"] = col_or_default(out, "company").fillna("").astype(str).str.strip()
    out["Source"] = col_or_default(out, "source").fillna("").astype(str).str.strip()

    out["Job Title"] = col_or_default(out, "title").fillna("").astype(str).str.strip()
    out["Department"] = col_or_default(out, "department").fillna("").astype(str).str.strip()
    out["Department"] = out["Department"].replace("", "Not specified")

    out["Job Type"] = col_or_default(out, "employment_type").apply(standardize_job_type)
    out["Work Setup"] = col_or_default(out, "workplace_type").apply(standardize_work_setup)
    out["Remote"] = [
        standardize_remote(remote_value, work_setup)
        for remote_value, work_setup in zip(col_or_default(out, "is_remote"), out["Work Setup"])
    ]
    out["Date Posted"] = pd.to_datetime(col_or_default(out, "posted_at"), errors="coerce")
    out["Date Closed"] = pd.to_datetime(col_or_default(out, "close_time"), errors="coerce")
    out["Job Status"] = col_or_default(out, "status").apply(standardize_status)
    out["Application Link"] = col_or_default(out, "apply_url").fillna("").astype(str).str.strip()

    # JD-text enrichment (Muse #16): where the source board did not state a
    # work setup, look at the fetched JD text and fill in only what the text
    # actually states. Location/Salary come from the JD record's structured
    # fields when present; otherwise they stay blank (honest "not disclosed",
    # never invented).
    out["Location"] = ""
    out["Salary"] = ""
    if jd_records:
        for idx, row in out.iterrows():
            rec = jd_records.get(str(row["Application Link"]).strip().lower().rstrip("/"))
            if not rec:
                continue
            out.at[idx, "Location"] = str(rec.get("location") or "").strip()
            out.at[idx, "Salary"] = str(rec.get("salary") or "").strip()
            if str(row["Work Setup"]) == "Unknown":
                text = " ".join(
                    part for part in (
                        str(row.get("Job Title", "") or ""),
                        str(rec.get("location") or ""),
                        str(rec.get("text") or ""),
                    ) if part
                )
                setup = classify_work_setup(text)
                if setup:
                    out.at[idx, "Work Setup"] = setup
                    out.at[idx, "Remote"] = standardize_remote(
                        1 if setup == "Remote" else 0, setup
                    )

    final_cols = [
        "Source",
        "Company",
        "Job Group",
        "Job Title",
        "Department",
        "Job Type",
        "Work Setup",
        "Remote",
        "Location",
        "Salary",
        "Date Posted",
        "Date Closed",
        "Job Status",
        "Application Link",
    ]
    out = out[final_cols].copy()
    out = out.sort_values(["Date Posted", "Job Title"], ascending=[False, True], na_position="last")

    # Snapshot the best-known enriched fields per role BEFORE dedupe: dedupe
    # keeps one row per role (the newest), which may be a board copy without
    # a JD record, while a collapsed copy may carry the stated fields.
    def _role_key(row):
        return (normalize_text(row["Job Title"]).lower(), normalize_text(row["Company"]).lower())

    best_by_role: dict = {}
    for _, row in out.iterrows():
        key = _role_key(row)
        cur = best_by_role.get(key, {})
        for field in ("Work Setup", "Location", "Salary"):
            val = str(row.get(field) or "").strip()
            if val and val.lower() != "unknown" and not cur.get(field):
                cur[field] = val
        best_by_role[key] = cur

    # Cross-board dedupe at ingest (Duplicate Sources/Count preserved).
    out = dedupe_cross_board(out.reset_index(drop=True))

    # Backfill any still-unknown fields from the collapsed copies.
    for idx, row in out.iterrows():
        best = best_by_role.get(_role_key(row), {})
        for field in ("Work Setup", "Location", "Salary"):
            cur_val = str(row.get(field) or "").strip()
            if (not cur_val or cur_val.lower() == "unknown") and best.get(field):
                out.at[idx, field] = best[field]
                if field == "Work Setup":
                    out.at[idx, "Remote"] = standardize_remote(
                        1 if best[field] == "Remote" else 0, best[field]
                    )
    return out


def build_summary(raw_df: pd.DataFrame, analyst_df: pd.DataFrame) -> pd.DataFrame:
    raw_status = col_or_default(raw_df, "status").fillna("").astype(str).str.lower()
    analyst_status = col_or_default(analyst_df, "Job Status").fillna("").astype(str)

    summary_rows = [
        {"Metric": "Total NZ jobs", "Value": len(raw_df)},
        {"Metric": "Open NZ jobs", "Value": int((raw_status == "active").sum())},
        {"Metric": "Closed NZ jobs", "Value": int((raw_status == "closed").sum())},
        {"Metric": "Analyst sheet rows", "Value": len(analyst_df)},
        {"Metric": "Open analyst jobs", "Value": int((analyst_status == "Active").sum())},
        {"Metric": "Closed analyst jobs", "Value": int((analyst_status == "Closed").sum())},
        {"Metric": "Latest analyst post date", "Value": analyst_df["Date Posted"].max() if not analyst_df.empty else pd.NaT},
        {"Metric": "Latest analyst close date", "Value": analyst_df["Date Closed"].max() if not analyst_df.empty else pd.NaT},
    ]
    if "source" in raw_df.columns:
        counts = raw_df["source"].fillna("unknown").astype(str).value_counts()
        summary_rows.extend(
            {"Metric": f"Jobs from {name}", "Value": int(count)}
            for name, count in counts.items()
        )
    return pd.DataFrame(summary_rows)


def build_readme() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Field": [
                "Source",
                "Job Group",
                "Job Title",
                "Department",
                "Job Type",
                "Work Setup",
                "Remote",
                "Date Posted",
                "Date Closed",
                "Job Status",
                "Application Link",
                "Location",
                "Salary",
                "Duplicate Sources",
                "Duplicate Count",
            ],
            "Meaning": [
                "Job board the listing came from: seek, trademe, govt, linkedin, or hf (cached mirror).",
                "Broad group based on words found in the job title.",
                "The advertised role title.",
                "Business area or team, if provided by the source.",
                "Simple job type such as Full-time, Part-time, Contract, Casual, or Fixed-term.",
                "How the job is expected to be worked: On-site, Hybrid, Remote, or Unknown.",
                "Simple Yes / No / Unknown field for remote work.",
                "When the job was posted.",
                "When the job was marked closed, if available.",
                "Whether the job is currently Active or Closed.",
                "Direct link to the job listing.",
                "Location stated in the fetched JD record, blank when not disclosed.",
                "Salary stated in the fetched JD record, blank when not disclosed.",
                "Other boards the same role also appeared on (cross-board dedupe at ingest).",
                "How many extra boards carried the same role (0 = unique).",
            ],
        }
    )


def autofit_worksheet(writer, sheet_name: str, df: pd.DataFrame):
    worksheet = writer.sheets[sheet_name]
    worksheet.freeze_panes(1, 0)

    if len(df.columns) > 0:
        worksheet.autofilter(0, 0, max(len(df), 1), len(df.columns) - 1)

    for i, col in enumerate(df.columns):
        values = df[col].fillna("").astype(str)
        longest_value = 0
        if not values.empty:
            longest = values.str.len().max()
            longest_value = int(longest) if pd.notna(longest) and longest > 0 else 0
        header_len = len(str(col))
        width = min(max(longest_value, header_len) + 2, 40)
        worksheet.set_column(i, i, width)


def write_excel_outputs(raw_df: pd.DataFrame, analyst_df: pd.DataFrame, summary_df: pd.DataFrame, readme_df: pd.DataFrame):
    raw_for_excel = raw_df.sort_values(["posted_at", "title"], ascending=[False, True], na_position="last").copy()

    with pd.ExcelWriter(
        MASTER_XLSX_PATH,
        engine="xlsxwriter",
        datetime_format="yyyy-mm-dd hh:mm:ss",
        date_format="yyyy-mm-dd",
    ) as writer:
        raw_for_excel.to_excel(writer, sheet_name="Raw Data", index=False)
        summary_df.to_excel(writer, sheet_name="Summary", index=False)
        analyst_df.to_excel(writer, sheet_name="Analyst Roles", index=False)
        readme_df.to_excel(writer, sheet_name="Read Me", index=False)

        autofit_worksheet(writer, "Raw Data", raw_for_excel)
        autofit_worksheet(writer, "Summary", summary_df)
        autofit_worksheet(writer, "Analyst Roles", analyst_df)
        autofit_worksheet(writer, "Read Me", readme_df)

    with pd.ExcelWriter(
        ANALYST_XLSX_PATH,
        engine="xlsxwriter",
        datetime_format="yyyy-mm-dd hh:mm:ss",
        date_format="yyyy-mm-dd",
    ) as writer:
        analyst_df.to_excel(writer, sheet_name="Analyst Roles", index=False)
        readme_df.to_excel(writer, sheet_name="Read Me", index=False)

        autofit_worksheet(writer, "Analyst Roles", analyst_df)
        autofit_worksheet(writer, "Read Me", readme_df)


def _browser_adapters() -> dict:
    """Browser-rendered boards (Trade Me, Govt Jobs, LinkedIn) via Playwright."""
    try:
        import browser_sources
    except Exception as exc:  # pragma: no cover - environment dependent
        print(f"Browser sources unavailable ({str(exc)[:100]}); using SEEK only.")
        return {}
    return {
        "trademe": browser_sources.fetch_trademe_dataframe,
        "govt": browser_sources.fetch_govt_dataframe,
        "linkedin": browser_sources.fetch_linkedin_dataframe,
    }


ALL_ADAPTERS = {"seek": fetch_seek_dataframe, **_browser_adapters()}

# Default: every board we can reach. Override with NZ_SOURCES=seek,linkedin,...
DEFAULT_SOURCES = ",".join(ALL_ADAPTERS.keys())
REQUESTED_SOURCES = [
    name.strip().lower()
    for name in os.environ.get("NZ_SOURCES", DEFAULT_SOURCES).split(",")
    if name.strip()
]

SOURCE_ADAPTERS = [(name, ALL_ADAPTERS[name]) for name in REQUESTED_SOURCES if name in ALL_ADAPTERS]


def fetch_hf_fallback_dataframe() -> "pd.DataFrame":
    # Lazy import: huggingface_hub is only needed by this fallback path, and
    # keeping it out of module import lets the pure helpers (dedupe,
    # enrichment) be tested in environments without it.
    from huggingface_hub import HfFileSystem

    fs = HfFileSystem()

    # Fallback for when the public SEEK endpoint is unreachable: use the
    # cached HF change files (the dataset author stopped publishing updates
    # in late September 2026, so this fallback is currently stale).
    remote_files = list_remote_change_files(fs)
    if not remote_files:
        raise FileNotFoundError(f"No remote parquet files found from {START_FROM} onward.")

    download_remote_files(fs, remote_files)

    local_files = local_files_from_start()
    if not local_files:
        raise FileNotFoundError(f"No local parquet files found from {START_FROM} onward.")

    frames = []
    for file_path in local_files:
        try:
            subset = read_nz_subset(file_path)
            if not subset.empty:
                frames.append(subset)
        except Exception as e:
            print(f"Skipping {file_path.name}: {e}")

    if not frames:
        raise ValueError("No New Zealand rows found in the selected parquet files.")

    raw_df = pd.concat(frames, ignore_index=True)
    raw_df["source"] = "hf"
    return raw_df


def fetch_all_sources() -> list[tuple[str, "pd.DataFrame"]]:
    collected = []
    for source_name, fetcher in SOURCE_ADAPTERS:
        print(f"Source {source_name}: fetching...")
        try:
            df = fetcher()
        except Exception as exc:
            print(f"Source {source_name}: fetch failed ({exc}); skipping.")
            continue
        if df is None or df.empty:
            print(f"Source {source_name}: no rows.")
            continue
        tagged = df.copy()
        tagged["source"] = source_name
        print(f"Source {source_name}: {len(tagged)} rows.")
        collected.append((source_name, tagged))
    return collected


def main():
    sources = fetch_all_sources()
    if not sources:
        print("No live source returned rows; trying the cached HF mirror.")
        try:
            fallback = fetch_hf_fallback_dataframe()
        except Exception as exc:
            raise FileNotFoundError(f"No job sources returned rows and HF fallback failed: {exc}")
        sources = [("hf", fallback)]

    frames = [df for _, df in sources]
    raw_df = frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
    source_names = ", ".join(name for name, _ in sources)

    raw_df = prepare_datetime_columns(raw_df)

    if "fetched_time" in raw_df.columns:
        raw_df = raw_df.sort_values("fetched_time", ascending=False, na_position="last")

    if "id" in raw_df.columns:
        raw_df = raw_df.drop_duplicates(subset=["id"], keep="first")
    else:
        raw_df = raw_df.drop_duplicates()

    raw_df = raw_df.reset_index(drop=True)
    raw_df = raw_df[
        raw_df["country"].fillna("").astype(str).str.contains(r"new zealand|^nz$", case=False, regex=True)
    ].reset_index(drop=True)

    jd_records = jd_records_by_url(PROJECT_DIR / "nz-job-hunt" / "jds")
    analyst_df = build_analyst_roles(raw_df, jd_records=jd_records or None)
    summary_df = build_summary(raw_df, analyst_df)
    readme_df = build_readme()

    raw_df.to_parquet(MASTER_PATH, index=False)
    analyst_df.to_parquet(ANALYST_PATH, index=False)

    write_excel_outputs(raw_df, analyst_df, summary_df, readme_df)

    print(f"Sources: {source_names}")
    print(f"Rows pulled: {len(raw_df)}")
    print(f"Analyst rows (after ingest dedupe): {len(analyst_df)}")
    if "Work Setup" in analyst_df.columns:
        disclosed = int((analyst_df["Work Setup"].astype(str).str.strip().str.lower() != "unknown").sum())
        print(f"Work Setup disclosed: {disclosed}/{len(analyst_df)}")
    if "Duplicate Count" in analyst_df.columns:
        dupes = int(pd.to_numeric(analyst_df["Duplicate Count"], errors="coerce").fillna(0).sum())
        print(f"Cross-board repeats collapsed: {dupes}")
    print(f"Saved master parquet: {MASTER_PATH}")
    print(f"Saved analyst parquet: {ANALYST_PATH}")
    print(f"Saved master workbook: {MASTER_XLSX_PATH}")
    print(f"Saved analyst workbook: {ANALYST_XLSX_PATH}")


if __name__ == "__main__":
    main()