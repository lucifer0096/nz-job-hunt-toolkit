import json
import os
import re
import pandas as pd
import streamlit as st
from pathlib import Path
from build_info import LAST_SYNC

st.set_page_config(
    page_title="NZ Analyst Jobs Explorer",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent
DATA_PATH = PROJECT_DIR / "data" / "gold" / "analyst_roles.parquet"
DATASET_URL = "https://openjobdata.com"
DOCS_URL = "https://openjobdata.com/documentation"

SOURCE_LABELS = {
    "seek": "SEEK NZ",
    "trademe": "Trade Me Jobs",
    "linkedin": "LinkedIn NZ",
    "govt": "NZ Government",
    "hf": "Cached mirror",
}

ACCENT = "#2dd4bf"
ACCENT_2 = "#60a5fa"
INK = "#0a0f1c"


def inject_custom_css():
    st.markdown(
        """
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

            .stApp {
                background: #0a0f1c;
                color: #e6eaf2;
            }

            .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6,
            .stApp p, .stApp span, .stApp label {
                font-family: 'Inter', 'Helvetica Neue', sans-serif;
            }

            section[data-testid="stSidebar"] {
                background: #0d1426;
                border-right: 1px solid rgba(148, 163, 184, 0.12);
            }

            section[data-testid="stSidebar"] p,
            section[data-testid="stSidebar"] span,
            section[data-testid="stSidebar"] label {
                color: #94a3b8;
            }

            /* Hero */
            .hero {
                padding: 1.4rem 0 0.6rem 0;
            }
            .hero-pill {
                display: inline-flex;
                align-items: center;
                gap: 8px;
                padding: 6px 14px;
                border-radius: 999px;
                border: 1px solid rgba(45, 212, 191, 0.35);
                background: rgba(45, 212, 191, 0.08);
                color: #5eead4;
                font-size: 0.7rem;
                font-weight: 700;
                letter-spacing: 0.14em;
                text-transform: uppercase;
            }
            .hero h1 {
                font-size: 2.5rem;
                font-weight: 800;
                letter-spacing: -0.02em;
                line-height: 1.08;
                margin: 0.9rem 0 0.5rem;
                background: linear-gradient(92deg, #5eead4 10%, #60a5fa 90%);
                -webkit-background-clip: text;
                background-clip: text;
                color: transparent;
            }
            .hero p {
                color: #94a3b8;
                font-size: 1.02rem;
                line-height: 1.55;
                margin: 0;
                max-width: 760px;
            }

            /* KPI cards */
            .kpi-card {
                background: linear-gradient(155deg, rgba(45, 212, 191, 0.09), rgba(96, 165, 250, 0.05) 55%, rgba(148, 163, 184, 0.05));
                border: 1px solid rgba(148, 163, 184, 0.16);
                border-radius: 18px;
                padding: 1.05rem 1.15rem 0.9rem;
                box-shadow: 0 10px 30px rgba(2, 6, 23, 0.35);
            }
            .kpi-label {
                font-size: 0.68rem;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.1em;
                color: #94a3b8;
            }
            .kpi-value {
                font-size: 2rem;
                font-weight: 800;
                color: #5eead4;
                margin-top: 0.2rem;
                line-height: 1.05;
                font-variant-numeric: tabular-nums;
            }
            .kpi-sub {
                font-size: 0.78rem;
                color: #64748b;
                margin-top: 0.25rem;
            }

            /* Freshness strip */
            .meta-strip {
                border: 1px solid rgba(148, 163, 184, 0.18);
                background: rgba(148, 163, 184, 0.05);
                border-radius: 14px;
                padding: 0.7rem 1rem;
                font-size: 0.88rem;
                color: #94a3b8;
            }
            .meta-strip strong {
                color: #cbd5e1;
            }
            .meta-sep {
                margin: 0 8px;
                color: #475569;
            }
            .dot {
                display: inline-block;
                width: 9px;
                height: 9px;
                border-radius: 50%;
                background: #2dd4bf;
                box-shadow: 0 0 10px #2dd4bf;
                margin-right: 8px;
            }

            /* Chart cards */
            .card-title {
                font-size: 1.02rem;
                font-weight: 700;
                color: #f1f5f9;
                margin-bottom: 0.35rem;
                letter-spacing: -0.01em;
            }
            .chart-empty {
                color: #64748b;
                font-size: 0.9rem;
                padding: 2rem 0;
                text-align: center;
            }
            .section-note {
                color: #94a3b8;
                font-size: 0.94rem;
                line-height: 1.5;
            }
            .footer-note {
                text-align: center;
                color: #64748b;
                font-size: 0.8rem;
                padding: 1.8rem 0 1rem;
            }

            /* Tabs */
            .stTabs [data-baseweb="tab-list"] {
                gap: 8px;
            }
            .stTabs [data-baseweb="tab"] {
                border-radius: 10px;
                padding: 8px 18px;
                font-weight: 600;
            }

            /* Buttons */
            .stButton button,
            .stDownloadButton button,
            .stForm button {
                border-radius: 10px;
                font-weight: 600;
            }

            /* Sidebar widgets */
            section[data-testid="stSidebar"] input[type="text"],
            section[data-testid="stSidebar"] input[type="date"],
            section[data-testid="stSidebar"] select,
            section[data-testid="stSidebar"] textarea {
                background: #0a0f1c;
                color: #e6eaf2;
                border: 1px solid rgba(148, 163, 184, 0.25);
                border-radius: 10px;
            }

            /* ---- Revamped tracker additions ---- */
            .kpi-card--secondary {
                border: 1px solid rgba(148, 163, 184, 0.14);
                background: rgba(13, 20, 38, 0.6);
            }
            .kpi-value--sm { font-size: 1.5rem; }
            .filtered-banner {
                padding: 0.7rem 1rem;
                border-radius: 12px;
                border: 1px solid rgba(45, 212, 191, 0.35);
                background: rgba(45, 212, 191, 0.08);
                color: #5eead4;
                margin-bottom: 0.8rem;
                font-size: 0.92rem;
            }
            .filtered-banner.master-banner {
                border-color: rgba(96, 165, 250, 0.35);
                background: rgba(96, 165, 250, 0.08);
                color: #93c5fd;
            }
            .kpi-card {
                padding: 1rem 1.1rem;
                border-radius: 14px;
                border: 1px solid rgba(148, 163, 184, 0.16);
                background: linear-gradient(135deg, rgba(13, 20, 38, 0.95), rgba(10, 15, 28, 0.95));
                transition: transform 0.15s ease, border-color 0.15s ease;
            }
            .kpi-card:hover {
                transform: translateY(-2px);
                border-color: rgba(45, 212, 191, 0.45);
            }
            .kpi-label {
                font-size: 0.72rem;
                text-transform: uppercase;
                letter-spacing: 0.12em;
                color: #94a3b8;
                margin-bottom: 0.35rem;
            }
            .kpi-value {
                font-size: 1.85rem;
                font-weight: 800;
                color: #e6eaf2;
                line-height: 1.1;
            }
            .kpi-sub { color: #94a3b8; font-size: 0.78rem; margin-top: 0.3rem; }

            /* Tabs styling */
            .stTabs [data-baseweb="tab-list"] { gap: 0.4rem; }
            .stTabs [data-baseweb="tab"] {
                border-radius: 10px;
                padding: 0.5rem 1rem;
                background: rgba(13, 20, 38, 0.6);
                border: 1px solid rgba(148, 163, 184, 0.14);
            }
            .stTabs [aria-selected="true"] {
                border-color: rgba(45, 212, 191, 0.5);
                background: rgba(45, 212, 191, 0.08);
                color: #5eead4;
            }

            /* Dataframe container */
            div[data-testid="stDataFrame"] { border-radius: 12px; overflow: hidden; }

            /* Download buttons */
            .stDownloadButton button {
                border-radius: 10px;
                border: 1px solid rgba(45, 212, 191, 0.35);
                background: rgba(45, 212, 191, 0.08);
                color: #5eead4;
                font-weight: 600;
            }
            .stDownloadButton button:hover { background: rgba(45, 212, 191, 0.18); }

            /* Buttons */
            .stButton button { border-radius: 10px; }

            /* Hero refinements */
            .hero-pill .dot {
                width: 7px; height: 7px; border-radius: 50%;
                background: #2dd4bf; display: inline-block;
            }

            /* Section titles */
            .stApp h2, .stApp h3 { letter-spacing: -0.01em; }

            /* ---- Further UI revamp ---- */
            .stApp { background: radial-gradient(1200px 600px at 50% -50px, rgba(45,212,191,0.05), transparent), #0a0f1c; }
            h1, h2, h3 { margin-top: 0.4rem; }
            .block-container { padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1500px; }
            [data-testid="stAppViewContainer"] { scroll-behavior: smooth; }

            /* Section notes */
            .section-note {
                background: rgba(13, 20, 38, 0.55);
                border: 1px solid rgba(148, 163, 184, 0.14);
                border-left: 3px solid #2dd4bf;
                padding: 0.75rem 1rem;
                border-radius: 10px;
                color: #94a3b8;
                margin-bottom: 1rem;
            }
            .section-note strong { color: #e6eaf2; }

            /* Chart cards */
            [data-testid="stVerticalBlockBorderWrapper"] {
                border-radius: 14px !important;
                border-color: rgba(148, 163, 184, 0.14) !important;
            }
            .card-title {
                font-size: 1.02rem;
                font-weight: 700;
                color: #f1f5f9;
                margin-bottom: 0.6rem;
                letter-spacing: -0.01em;
            }

            /* KPI card refined */
            .kpi-card { height: 100%; min-height: 108px; }

            /* Top-level tabs polish */
            .stTabs { margin-top: 0.5rem; }
            .stTabs [data-baseweb="tab-list"] { 
                background: rgba(13, 20, 38, 0.5); 
                padding: 0.35rem; 
                border-radius: 12px; 
                border: 1px solid rgba(148, 163, 184, 0.14);
            }
            .stTabs [data-baseweb="tab"] { font-weight: 600; }
            .stTabs [data-baseweb="tab-panel"] { padding-top: 1rem; }

            /* Sidebar revamp */
            section[data-testid="stSidebar"] .stForm { border: none; }
            section[data-testid="stSidebar"] h1, 
            section[data-testid="stSidebar"] h2 { color: #e6eaf2; }
            section[data-testid="stSidebar"] [data-testid="stForm"] { 
                border: 1px solid rgba(148, 163, 184, 0.14); 
                border-radius: 12px; 
                padding: 0.6rem; 
            }
            section[data-testid="stSidebar"] button { border-radius: 10px; }

            /* Buttons */
            .stButton button, .stDownloadButton button {
                background: linear-gradient(135deg, rgba(45,212,191,0.12), rgba(96,165,250,0.12));
                border: 1px solid rgba(45, 212, 191, 0.35);
                color: #5eead4;
                font-weight: 600;
                transition: all 0.15s ease;
            }
            .stButton button:hover, .stDownloadButton button:hover { 
                background: linear-gradient(135deg, rgba(45,212,191,0.22), rgba(96,165,250,0.22)); 
                border-color: rgba(45, 212, 191, 0.55);
            }

            /* Dataframe scrolling + header */
            [data-testid="stDataFrame"] [role="columnheader"] { font-weight: 700 !important; }

            /* Expander */
            .stExpander { border-radius: 12px; border: 1px solid rgba(148, 163, 184, 0.14); }

            /* Caption + muted */
            .stCaption, [data-testid="stCaptionContainer"] { color: #94a3b8; }

            /* Hide fullscreen clutter */
            [data-testid="stAppToolbar"] { background: transparent; }

            /* Metric styling */
            [data-testid="stMetric"] { 
                background: rgba(13, 20, 38, 0.55); 
                padding: 0.6rem 0.8rem; 
                border-radius: 12px; 
                border: 1px solid rgba(148, 163, 184, 0.14); 
            }
            [data-testid="stMetricValue"] { color: #5eead4; }
            [data-testid="stMetricLabel"] { color: #94a3b8; }

            /* Progress bar */
            [data-testid="stProgress"] > div { background: rgba(148,163,184,0.2); }

            /* Scrollbar */
            ::-webkit-scrollbar { width: 10px; height: 10px; }
            ::-webkit-scrollbar-track { background: rgba(13,20,38,0.5); }
            ::-webkit-scrollbar-thumb { background: rgba(45,212,191,0.35); border-radius: 8px; }
            ::-webkit-scrollbar-thumb:hover { background: rgba(45,212,191,0.55); }

            /* Footer */
            .footer-note { color: #94a3b8; font-size: 0.82rem; margin-top: 1.2rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )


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


@st.cache_data
def load_data(path_str: str, file_mtime: float) -> pd.DataFrame:
    _ = file_mtime
    df = pd.read_parquet(path_str)

    for col in ["Date Posted", "Date Closed"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")

    text_cols = [
        "Source",
        "Company",
        "Job Group",
        "Job Title",
        "Department",
        "Job Type",
        "Work Setup",
        "Remote",
        "Job Status",
        "Application Link",
    ]
    for col in text_cols:
        if col in df.columns:
            df[col] = df[col].fillna("").astype(str)

    return df


JOB_HUNT_SCORES_PATH = Path(os.environ.get("NZ_JOBS_SCORES", str(PROJECT_DIR / "nz-job-hunt" / "scores.json")))
JOB_HUNT_TRACKER_PATH = Path(os.environ.get("NZ_JOBS_TRACKER", str(PROJECT_DIR / "nz-job-hunt" / "applications.xlsx")))


@st.cache_data
def load_tracker_file(path_str: str, file_mtime: float) -> pd.DataFrame | None:
    _ = file_mtime
    try:
        return pd.read_excel(path_str, sheet_name="Applications")
    except Exception:
        return None


def read_tracker_upload(uploaded) -> pd.DataFrame | None:
    try:
        return pd.read_excel(uploaded, sheet_name="Applications")
    except Exception:
        return None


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


@st.cache_data
def _job_key(v) -> str:
    s = str(v or "").strip()
    m = re.search(r"/job/(\d+)", s)
    return m.group(1) if m else s.lower()


def load_job_hunt_scores() -> dict:
    path = JOB_HUNT_SCORES_PATH
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    items = data if isinstance(data, list) else [data]
    lookup: dict[str, dict] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        jd_key = str(item.get("jd") or "").strip()
        if not jd_key:
            continue
        lookup[jd_key] = item
        jid = _job_key(jd_key)
        if jid:
            lookup["job:" + jid] = item
    return lookup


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


def apply_scores(df: pd.DataFrame, scores: dict) -> pd.DataFrame:
    if df.empty or not scores:
        return df
    scored = df.copy()
    ats_values: list = []
    rec_values: list = []
    for _, row in scored.iterrows():
        link = str(row.get("Application Link") or "").strip()
        entry = scores.get(_job_key(link))
        if entry is None:
            entry = scores.get(link) or {}
        ats = entry.get("ats_score")
        fit = entry.get("fit_score")
        ats_values.append(int(round(float(ats))) if ats is not None else None)
        rec_values.append(recommend_action(str(entry.get("band") or ""), fit, ats) if entry else None)
    scored["ATS Score"] = ats_values
    scored["Recommended Fit"] = rec_values
    return scored


FILTER_DEFAULTS = {
    "search_text": "",
    "date_posted_range": None,
    "job_groups": [],
    "job_types": [],
    "work_setups": [],
    "remote_values": [],
    "statuses": ["Active"],
    "sources": [],
    "sort_option": "Newest posted",
}


def _reset_filters():
    for key in FILTER_DEFAULTS:
        st.session_state.pop(key, None)


def render_sidebar_filters(df: pd.DataFrame) -> dict:
    st.sidebar.title("Filters")
    st.sidebar.caption("Default view shows active roles only.")

    with st.sidebar.form("filters_form"):
        search_text = st.text_input("Search job title", key="search_text")

        posted_dates = (
            df["Date Posted"].dropna()
            if "Date Posted" in df.columns
            else pd.Series(dtype="datetime64[ns]")
        )

        selected_range = None
        if not posted_dates.empty:
            min_posted = posted_dates.min().date()
            max_posted = posted_dates.max().date()
            selected_range = st.date_input(
                "Date posted range",
                value=(min_posted, max_posted),
                min_value=min_posted,
                max_value=max_posted,
                format="YYYY-MM-DD",
                key="date_posted_range",
            )

        job_groups = st.multiselect(
            "Job Group",
            sorted([x for x in df["Job Group"].unique() if x]) if "Job Group" in df.columns else [],
            key="job_groups",
        )
        if "Source" in df.columns:
            sources = st.multiselect(
                "Job board",
                sorted([x for x in df["Source"].unique() if x]),
                format_func=lambda value: SOURCE_LABELS.get(value, value),
                key="sources",
            )
        else:
            sources = []
        job_types = st.multiselect(
            "Job Type",
            sorted([x for x in df["Job Type"].unique() if x]) if "Job Type" in df.columns else [],
            key="job_types",
        )
        work_setups = st.multiselect(
            "Work Setup",
            sorted([x for x in df["Work Setup"].unique() if x]) if "Work Setup" in df.columns else [],
            key="work_setups",
        )
        remote_values = st.multiselect(
            "Remote",
            sorted([x for x in df["Remote"].unique() if x]) if "Remote" in df.columns else [],
            key="remote_values",
        )

        statuses_available = (
            sorted([x for x in df["Job Status"].unique() if x]) if "Job Status" in df.columns else []
        )
        statuses = st.multiselect(
            "Job Status",
            statuses_available,
            default=["Active"] if "Active" in statuses_available else [],
            key="statuses",
        )

        sort_option = st.selectbox(
            "Sort by",
            ["Newest posted", "Oldest posted", "Recently closed", "Job title A-Z"],
            key="sort_option",
        )

        submitted = st.form_submit_button("Apply filters", width="stretch")

    st.sidebar.markdown("---")
    st.sidebar.subheader("Source")
    st.sidebar.markdown(f"[OpenJobData]({DATASET_URL})")
    st.sidebar.markdown(f"[Documentation]({DOCS_URL})")
    st.sidebar.markdown("**Live boards:** SEEK NZ, Trade Me Jobs, LinkedIn NZ and NZ Government jobs are synced daily. Indeed (Cloudflare) and ZEIL (unreachable) are not yet automated, but any role you find there works through the apply-link workflow.")
    st.sidebar.button("Reset filters", on_click=_reset_filters, width="stretch")

    return {
        "search_text": search_text,
        "selected_range": selected_range,
        "job_groups": job_groups,
        "job_types": job_types,
        "work_setups": work_setups,
        "remote_values": remote_values,
        "statuses": statuses,
        "sources": sources,
        "sort_option": sort_option,
        "submitted": submitted,
    }


def apply_filters(df: pd.DataFrame, filters: dict) -> pd.DataFrame:
    filtered = df.copy()

    selected_range = filters.get("selected_range")
    if isinstance(selected_range, tuple) and len(selected_range) == 2 and "Date Posted" in filtered.columns:
        start_date, end_date = selected_range
        filtered = filtered[
            filtered["Date Posted"].dt.date.between(start_date, end_date)
        ]

    search_text = filters.get("search_text")
    if search_text and "Job Title" in filtered.columns:
        filtered = filtered[
            filtered["Job Title"].str.contains(search_text, case=False, na=False)
        ]

    for col_name, selected_values in [
        ("Job Group", filters.get("job_groups")),
        ("Job Type", filters.get("job_types")),
        ("Work Setup", filters.get("work_setups")),
        ("Remote", filters.get("remote_values")),
        ("Job Status", filters.get("statuses")),
        ("Source", filters.get("sources")),
    ]:
        if selected_values and col_name in filtered.columns:
            filtered = filtered[filtered[col_name].isin(selected_values)]

    sort_option = filters.get("sort_option", "Newest posted")
    if sort_option == "Newest posted" and "Date Posted" in filtered.columns:
        filtered = filtered.sort_values("Date Posted", ascending=False, na_position="last")
    elif sort_option == "Oldest posted" and "Date Posted" in filtered.columns:
        filtered = filtered.sort_values("Date Posted", ascending=True, na_position="last")
    elif sort_option == "Recently closed" and "Date Closed" in filtered.columns:
        filtered = filtered.sort_values("Date Closed", ascending=False, na_position="last")
    elif sort_option == "Job title A-Z" and "Job Title" in filtered.columns:
        filtered = filtered.sort_values("Job Title", ascending=True, na_position="last")

    return filtered.reset_index(drop=True)


def render_header():
    st.markdown(
        """
        <div class="hero">
            <div class="hero-pill"><span class="dot"></span>Live data · NZ job boards · updated daily</div>
            <h1>Find your next analytics role</h1>
            <p>
                Data analyst, business analytics, insights, reporting, BI,
                application specialist and related roles across New Zealand —
                synced from SEEK NZ, Trade Me Jobs, LinkedIn NZ and NZ
                Government. <strong>Master list</strong> on <em>Applications</em>,
                <strong>Filtered</strong> tab shows roles matching
                <strong>Match ≥ 60</strong> + <strong>ATS ≥ 70</strong>. Scan of
                jobs posted in the previous <strong>3 weeks</strong>, refreshed
                4× daily.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_cards(df: pd.DataFrame) -> None:
    total_jobs = len(df)
    active_jobs = int((df["Job Status"] == "Active").sum()) if "Job Status" in df.columns else 0
    closed_jobs = int((df["Job Status"] == "Closed").sum()) if "Job Status" in df.columns else 0
    latest_posted = df["Date Posted"].max() if "Date Posted" in df.columns and not df.empty else pd.NaT

    cards = [
        ("Filtered jobs", f"{total_jobs:,}", "shown through current filters"),
        ("Active jobs", f"{active_jobs:,}", "actively hiring now"),
        ("Closed jobs", f"{closed_jobs:,}", "recently closed listings"),
        ("Latest job posted", format_date(latest_posted), "newest job posting in view"),
    ]

    cols = st.columns(4)
    for col, (label, value, sub) in zip(cols, cards):
        with col:
            st.markdown(
                f"""
                <div class="kpi-card">
                    <div class="kpi-label">{label}</div>
                    <div class="kpi-value">{value}</div>
                    <div class="kpi-sub">{sub}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def freshness_strip(df: pd.DataFrame, file_updated_text: str):
    latest_posted = df["Date Posted"].max() if "Date Posted" in df.columns and not df.empty else pd.NaT
    tone = "ok"
    days_old = 99
    if pd.notna(latest_posted):
        days_old = int((pd.Timestamp.now(tz="UTC").date() - pd.Timestamp(latest_posted).date()).days)
        tone = "ok" if days_old <= 3 else "warn"
    dot_color = "#2dd4bf" if tone == "ok" else "#fbbf24"
    st.markdown(
        f"""
        <div class="meta-strip">
            <span class="dot" style="background: {dot_color}; box-shadow: 0 0 10px {dot_color};"></span>
            <strong>Data file updated:</strong> {file_updated_text}
            <span class="meta-sep">|</span>
            <strong>Workflow sync marker:</strong> {LAST_SYNC}
            <span class="meta-sep">|</span>
            <strong>Latest job posted:</strong> {format_date(latest_posted)}
        </div>
        """,
        unsafe_allow_html=True,
    )


def top_n_with_other(df: pd.DataFrame, column: str, top_n: int = 10) -> pd.DataFrame:
    if column not in df.columns or df.empty:
        return pd.DataFrame(columns=[column, "Jobs"])

    chart_df = (
        df[df[column].astype(str).str.strip() != ""]
        .groupby(column, dropna=False)
        .size()
        .reset_index(name="Jobs")
        .sort_values("Jobs", ascending=False)
    )

    if len(chart_df) <= top_n:
        return chart_df

    top = chart_df.head(top_n).copy()
    other_sum = chart_df.iloc[top_n:]["Jobs"].sum()
    other_row = pd.DataFrame({column: ["Other"], "Jobs": [other_sum]})
    return pd.concat([top, other_row], ignore_index=True)


def jobs_by_group_chart(df: pd.DataFrame):
    chart_df = top_n_with_other(df, "Job Group", top_n=12)
    if chart_df.empty:
        st.markdown('<div class="chart-empty">No Job Group values available.</div>')
        return
    st.bar_chart(chart_df, x="Job Group", y="Jobs", color="#2dd4bf", horizontal=True, width="stretch")


def work_setup_chart(df: pd.DataFrame):
    chart_df = top_n_with_other(df, "Work Setup", top_n=10)
    if chart_df.empty:
        st.markdown('<div class="chart-empty">No Work Setup values available.</div>')
        return
    st.bar_chart(chart_df, x="Work Setup", y="Jobs", color="#60a5fa", horizontal=True, width="stretch")


def jobs_by_source_chart(df: pd.DataFrame):
    if "Source" not in df.columns:
        st.markdown('<div class="chart-empty">No source data available.</div>')
        return
    chart_df = top_n_with_other(df, "Source", top_n=8)
    if chart_df.empty:
        st.markdown('<div class="chart-empty">No source data available.</div>')
        return
    chart_df["Board"] = chart_df["Source"].map(lambda value: SOURCE_LABELS.get(value, value))
    chart_df["Board"] = chart_df["Board"].astype(str).str.strip()

    # Plotly horizontal bar with explicit margins + dynamic height to avoid
    # title / content overlap inside the card.
    try:
        import plotly.express as px
        fig = px.bar(
            chart_df,
            x="Jobs",
            y="Board",
            orientation="h",
            color_discrete_sequence=["#2dd4bf"],
        )
        n = len(chart_df)
        fig.update_layout(
            margin=dict(l=8, r=24, t=8, b=8),
            height=max(240, n * 42),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#e6eaf2", size=13),
            xaxis_title="",
            yaxis_title="",
            bargap=0.35,
            showlegend=False,
        )
        fig.update_yaxes(categoryorder="total ascending", automargin=True, ticksuffix="  ")
        fig.update_xaxes(automargin=True, tickformat=",d", rangemode="tozero")
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        return
    except Exception:
        pass

    # Fallback
    st.bar_chart(chart_df, x="Board", y="Jobs", color="#2dd4bf", horizontal=True, width="stretch")


def status_chart(df: pd.DataFrame):
    chart_df = top_n_with_other(df, "Job Status", top_n=10)
    if chart_df.empty:
        st.markdown('<div class="chart-empty">No Job Status values available.</div>')
        return
    st.bar_chart(chart_df, x="Job Status", y="Jobs", color="#94a3b8", horizontal=True, width="stretch")


def postings_over_time_chart(df: pd.DataFrame):
    if df.empty or "Date Posted" not in df.columns:
        st.markdown('<div class="chart-empty">No posting date data available.</div>')
        return

    temp = df.dropna(subset=["Date Posted"]).copy()
    if temp.empty:
        st.markdown('<div class="chart-empty">No posting date data available.</div>')
        return

    temp["Posted Day"] = temp["Date Posted"].dt.date
    chart_df = (
        temp.groupby("Posted Day")
        .size()
        .reset_index(name="Jobs")
        .sort_values("Posted Day")
    )

    st.line_chart(chart_df, x="Posted Day", y="Jobs", width="stretch")


def render_overview(df: pd.DataFrame, file_updated_text: str):
    render_kpi_cards(df)
    freshness_strip(df, file_updated_text)

    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.markdown('<div class="card-title">Jobs by group</div>', unsafe_allow_html=True)
            jobs_by_group_chart(df)

    with right:
        with st.container(border=True):
            st.markdown('<div class="card-title">Work setup</div>', unsafe_allow_html=True)
            work_setup_chart(df)

    left2, right2 = st.columns(2)
    with left2:
        with st.container(border=True):
            st.markdown('<div class="card-title">Status mix</div>', unsafe_allow_html=True)
            status_chart(df)

    with right2:
        with st.container(border=True):
            st.markdown('<div class="card-title">Postings over time</div>', unsafe_allow_html=True)
            postings_over_time_chart(df)

    with st.container(border=True):
        st.markdown('<div class="card-title">Jobs by board</div>', unsafe_allow_html=True)
        jobs_by_source_chart(df)

    with st.expander("About this dataset"):
        st.markdown(
            """
            - This app focuses on analyst, analytics, BI, reporting, and related data roles in New Zealand.
            - Covered boards include SEEK NZ, Trade Me Jobs, LinkedIn NZ, and NZ Government jobs, which are synced daily by the GitHub Action. Indeed (Cloudflare-protected) and ZEIL (domain unreachable) are not automated; roles found there work through the apply-link workflow.
            - Job Group is inferred from role titles and should be treated as a browsing aid rather than a perfect classification.
            - The app includes both a file update time and a workflow sync marker to make freshness easier to verify.
            """
        )


def render_explorer(df: pd.DataFrame):
    st.markdown(
        '<div class="section-note">Use the sidebar filters to refine roles, then browse the full job table below.</div>',
        unsafe_allow_html=True,
    )

    if df.empty:
        st.markdown('<div class="chart-empty">No jobs match the selected filters.</div>')
        return

    display_cols = [
        "Company",
        "Job Title",
        "Work Setup",
        "Remote",
        "Date Posted",
        "Job Status",
        "ATS Score",
        "Recommended Fit",
        "Application Link",
    ]
    available_cols = [c for c in display_cols if c in df.columns]

    st.dataframe(
        df[available_cols],
        width="stretch",
        hide_index=True,
        height=620,
        column_config={
            "Application Link": st.column_config.LinkColumn(
                "Open role",
                display_text="Apply",
            ),
            "Date Posted": st.column_config.DatetimeColumn(
                "Date Posted",
                format="YYYY-MM-DD",
            ),
            "Date Closed": st.column_config.DatetimeColumn(
                "Date Closed",
                format="YYYY-MM-DD",
            ),
        },
    )

    csv_data = df[available_cols].to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download filtered data as CSV",
        data=csv_data,
        file_name="nz_analyst_jobs_filtered.csv",
        mime="text/csv",
    )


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


def _load_sheet(sheet_name: str) -> pd.DataFrame:
    if not JOB_HUNT_TRACKER_PATH.exists():
        return pd.DataFrame()
    try:
        return pd.read_excel(JOB_HUNT_TRACKER_PATH, sheet_name=sheet_name)
    except Exception:
        return pd.DataFrame()


def _add_recommendation(tracker: pd.DataFrame) -> pd.DataFrame:
    tracker = tracker.copy()
    if "Match Score" in tracker.columns and "ATS Score" in tracker.columns:
        tracker["Recommended Fit"] = [
            tracker_recommendation(_num(fit), _num(ats))
            for fit, ats in zip(tracker["Match Score"], tracker["ATS Score"])
        ]
    return tracker



def _norm_key(url) -> str:
    s = str(url or "").strip().lower()
    if not s:
        return ""
    # Match on SEEK job id (e.g. /job/96370012) regardless of domain (nz.seek.com vs www.seek.co.nz)
    m = re.search(r"/job/(\d+)", s)
    if m:
        return m.group(1)
    # strip query + fragments + trailing slash
    s = s.split("?")[0].split("#")[0].rstrip("/")
    return s


@st.cache_data(show_spinner=False)
def _gold_meta_by_url() -> dict:
    gold = PROJECT_DIR / "data" / "gold" / "analyst_roles.parquet"
    if not gold.exists():
        return {}
    try:
        df = pd.read_parquet(gold)
    except Exception:
        return {}
    out = {}
    for _, r in df.iterrows():
        url = str(r.get("Application Link", "") or "").strip()
        if not url:
            continue
        key = _norm_key(url)
        out[key] = r.to_dict()
    return out


@st.cache_data(show_spinner=False)
def _jd_info_by_url() -> dict:
    jd_dir = PROJECT_DIR / "nz-job-hunt" / "jds"
    mapping = {}
    if not jd_dir.exists():
        return mapping
    for p in jd_dir.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        url = str(data.get("url", "") or data.get("jd", "") or "").strip()
        if not url:
            continue
        mapping[_norm_key(url)] = data
    return mapping


@st.cache_data(show_spinner=False)
def _scores_by_url() -> dict:
    scores_path = PROJECT_DIR / "nz-job-hunt" / "scores.json"
    if not scores_path.exists():
        return {}
    try:
        data = json.loads(scores_path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return {}
    if isinstance(data, dict):
        data = list(data.values())
    out = {}
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        key = _norm_key(item.get("jd", ""))
        if key:
            out[key] = item
    return out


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


def _enrich_tracker(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    gold = _gold_meta_by_url()
    jds = _jd_info_by_url()
    scores = _scores_by_url()

    extra_cols = [
        "Date Posted", "Date Closing",
        "Posting Date", "End Date", "Job Type", "Company Size", "Company Size Rating",
        "Department", "Days Since Posted", "Days Until Close",
        "Match Skills", "Missing Skills", "Required Missing", "Eligibility",
        "Seniority", "Salary Info", "Flags", "Score Summary", "Score Band",
    ]
    for c in extra_cols:
        if c not in out.columns:
            out[c] = ""

    # Fill Company + Location + Work Mode + Source if missing
    for c in ["Company", "Location", "Work Mode", "Source"]:
        if c not in out.columns:
            out[c] = ""

    for idx, row in out.iterrows():
        url_key = _norm_key(row.get("Job URL", ""))
        meta = gold.get(url_key, {})
        jd = jds.get(url_key, {})
        score = scores.get(url_key, {})

        jd_text = str(jd.get("text", "") or "")
        if not jd_text and jd.get("txt"):
            jd_text = str(jd.get("txt", ""))

        # Company
        if not _str(out.at[idx, "Company"]):
            out.at[idx, "Company"] = _str(meta.get("Company", "")) or _str(jd.get("company", "")) or _str(score.get("company", ""))
        # Location
        if not _str(out.at[idx, "Location"]):
            out.at[idx, "Location"] = _str(jd.get("location", "")) or _extract_location(jd_text)
        # Work Mode
        if not _str(out.at[idx, "Work Mode"]):
            wm = _str(meta.get("Work Setup", "")) or _str(meta.get("Remote", "")) or _str(jd.get("employment_type", ""))
            out.at[idx, "Work Mode"] = wm
        # Source
        if not _str(out.at[idx, "Source"]):
            out.at[idx, "Source"] = _str(meta.get("Source", "")) or _str(jd.get("source", "")) or _str(score.get("source", ""))

        out.at[idx, "Job Type"] = _str(meta.get("Job Type", "")) or _str(jd.get("employment_type", ""))
        out.at[idx, "Department"] = _str(meta.get("Department", ""))

        # Posting Date
        posting_candidates = []
        for v in (row.get("Date Posted", ""), meta.get("Date Posted", ""), jd.get("date_posted", ""), row.get("Posting Date", "")):
            if v in (None, ""):
                continue
            try:
                if v != v:  # NaN / NaT
                    continue
            except Exception:
                pass
            if isinstance(v, str) and not v.strip():
                continue
            posting_candidates.append(v)
        posting = posting_candidates[0] if posting_candidates else ""
        out.at[idx, "Posting Date"] = _format_date(posting)
        out.at[idx, "Date Posted"] = out.at[idx, "Posting Date"]
        out.at[idx, "Days Since Posted"] = _days_since(posting)

        # End Date
        end_candidates = []
        for v in (row.get("Date Closing", ""), meta.get("Date Closed", ""), jd.get("valid_through", ""), _extract_end_date(jd_text), row.get("End Date", "")):
            if v in (None, ""):
                continue
            try:
                if v != v:  # NaN / NaT
                    continue
            except Exception:
                pass
            if isinstance(v, str) and not v.strip():
                continue
            end_candidates.append(v)
        end = end_candidates[0] if end_candidates else ""
        out.at[idx, "End Date"] = _format_date(end) or ("" if not end else _str(end))
        out.at[idx, "Date Closing"] = out.at[idx, "End Date"]
        out.at[idx, "Days Until Close"] = _days_until(end)

        # Company size
        size_raw, size_rating = _extract_company_size(jd_text)
        out.at[idx, "Company Size"] = size_raw or "Not specified"
        out.at[idx, "Company Size Rating"] = size_rating or "Not specified"

        # Scoring details from scores.json
        if score:
            matched = score.get("matched_skills", []) or []
            missing = score.get("missing_skills", []) or []
            req_missing = score.get("required_missing", []) or []
            eligibility = (score.get("eligibility", {}) or {}).get("status", "") if isinstance(score.get("eligibility"), dict) else ""
            seniority = score.get("seniority", {}) or {}
            salary_info = score.get("salary", {}) or {}
            flags = score.get("flags", []) or []
            out.at[idx, "Match Skills"] = ", ".join(str(x) for x in matched[:12])
            out.at[idx, "Missing Skills"] = ", ".join(str(x) for x in missing[:12])
            out.at[idx, "Required Missing"] = ", ".join(str(x) for x in req_missing[:12])
            out.at[idx, "Eligibility"] = _str(eligibility) or "unknown"
            if isinstance(seniority, dict):
                out.at[idx, "Seniority"] = f"ad={seniority.get('ad','')}, you={seniority.get('you','')}"
            if isinstance(salary_info, dict):
                out.at[idx, "Salary Info"] = (
                    f"ad=${salary_info.get('jd_low') or '?'}-${salary_info.get('jd_high') or '?'}, "
                    f"target=${salary_info.get('target') or '?'}"
                )
            out.at[idx, "Flags"] = "; ".join(str(f) for f in flags[:8])
            out.at[idx, "Score Summary"] = _str(score.get("summary", ""))
            out.at[idx, "Score Band"] = _str(score.get("band", ""))

    return out


def render_tracker():
    st.markdown(
        '<div class="section-note">Your application tracker, read from the master <strong>Applications</strong> sheet. '
        'The <strong>Filtered</strong> tab shows only roles matching <strong>Match Score ≥ 60</strong> and '
        '<strong>ATS Score ≥ 70</strong>, sorted best-first. Extra tabs break down company size, scoring details, '
        'and dates (posting + closing) so nothing overlaps. <strong>Master CVs</strong> in the repo are used for fit checks.</div>',
        unsafe_allow_html=True,
    )

    if not JOB_HUNT_TRACKER_PATH.exists():
        st.info(
            "No tracker file found at "
            f"`{JOB_HUNT_TRACKER_PATH}`. The tracker is personal data and is never committed, "
            "so upload `applications.xlsx` below to view it here."
        )
        st.caption("Tracker file not available locally. Your tracker data is stored in nz-job-hunt/applications.xlsx and is used by the daily sync workflow.")
        return

    master_raw = _load_sheet("Applications")
    if master_raw.empty:
        st.info("No tracker entries yet. The daily workflow will populate it, or run `python3 daily_job_hunt.py`.")
        return

    master = _add_recommendation(_enrich_tracker(master_raw))
    filtered_raw = _load_sheet("Filtered")
    filtered = _add_recommendation(_enrich_tracker(filtered_raw)) if not filtered_raw.empty else pd.DataFrame()

    # Fall back: compute filtered from master if Filtered sheet not available
    if filtered.empty and "Match Score" in master.columns and "ATS Score" in master.columns:
        mask = (master["Match Score"].apply(_num) >= 60) & (master["ATS Score"].apply(_num) >= 70)
        filtered = master[mask].sort_values("Match Score", ascending=False).reset_index(drop=True)

    total = len(master)
    filtered_total = len(filtered)

    match_vals = master["Match Score"].apply(_num) if "Match Score" in master.columns else pd.Series(dtype="float64")
    ats_vals = master["ATS Score"].apply(_num) if "ATS Score" in master.columns else pd.Series(dtype="float64")
    best_match = float(match_vals.max()) if len(match_vals) else 0.0
    avg_match = float(match_vals.mean()) if len(match_vals) else 0.0
    best_ats = float(ats_vals.max()) if len(ats_vals) else 0.0

    if "Status" in master.columns:
        status = master["Status"].fillna("").astype(str).str.strip()
        applied = int(status.isin(["Submitted", "Applied"]).sum())
        interviewing = int(status.isin(["Interview", "Offer"]).sum())
        skipped = int((status == "Skipped").sum())
    else:
        applied = interviewing = skipped = 0

    # KPI cards
    cards = [
        ("All tracked roles", f"{total:,}", "master list from last 3 weeks"),
        ("Matching roles", f"{filtered_total:,}", "Match ≥ 60 + ATS ≥ 70"),
        ("Best match", f"{best_match:.0f}", "highest match score"),
        ("Best ATS", f"{best_ats:.0f}", "highest ATS score"),
    ]
    cols = st.columns(4)
    for col, (label, value, sub) in zip(cols, cards):
        with col:
            st.markdown(
                f"""
                <div class="kpi-card">
                    <div class="kpi-label">{label}</div>
                    <div class="kpi-value">{value}</div>
                    <div class="kpi-sub">{sub}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    full_display = [
        "Company", "Job Title", "Status", "Match Score", "ATS Score", "Recommended Fit",
        "Date Posted", "Date Closing", "Date", "Days Since Posted", "Days Until Close",
        "Location", "Work Mode", "Job Type", "Source", "Department",
        "Company Size", "Company Size Rating", "Job URL", "Notes",
    ]

    slim_display = [
        "Company", "Job Title", "Match Score", "ATS Score", "Recommended Fit",
        "Date Posted", "Date Closing", "Location", "Work Mode", "Job URL",
    ]

    column_config = {
        "Job URL": st.column_config.LinkColumn("Open role", display_text="Apply"),
        "Match Score": st.column_config.ProgressColumn("Match Score", min_value=0, max_value=100, format="%.0f"),
        "ATS Score": st.column_config.ProgressColumn("ATS Score", min_value=0, max_value=100, format="%.0f"),
    }

    # ---- Shared filters ----
    with st.expander("🔍 Search & refine tracked roles", expanded=False):
        search = st.text_input("Search role, company, location", key="tracker_search", placeholder="e.g. Data Analyst, Auckland University...")
        min_match = st.slider("Minimum match score", 0, 100, 0, key="tracker_min_match")
        min_ats = st.slider("Minimum ATS score", 0, 100, 0, key="tracker_min_ats")
        rec_filter = st.multiselect("Recommended fit", ["Apply", "Consider", "Skip"], default=[], key="tracker_rec_filter")
        company_size_filter = st.multiselect(
            "Company size rating",
            ["Small", "Medium", "Large", "Enterprise", "Not specified"],
            default=[],
            key="tracker_company_size",
        )

    def _apply_user_filters(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df
        out = df
        if search:
            s = search.lower()
            masks = [out.get(c, pd.Series(dtype="object")).astype(str).str.lower().str.contains(s, na=False)
                     for c in ("Job Title", "Company", "Location") if c in out.columns]
            if masks:
                combined = masks[0]
                for m in masks[1:]:
                    combined = combined | m
                out = out[combined]
        if min_match and "Match Score" in out.columns:
            out = out[out["Match Score"].apply(_num) >= min_match]
        if min_ats and "ATS Score" in out.columns:
            out = out[out["ATS Score"].apply(_num) >= min_ats]
        if rec_filter and "Recommended Fit" in out.columns:
            out = out[out["Recommended Fit"].astype(str).isin(rec_filter)]
        if company_size_filter and "Company Size Rating" in out.columns:
            out = out[out["Company Size Rating"].astype(str).isin(company_size_filter)]
        return out

    def _render_table(df: pd.DataFrame, cols: list, height: int, dl_name: str, dl_label: str, key: str):
        available = [c for c in cols if c in df.columns]
        shown = _apply_user_filters(df)
        if not available:
            st.warning("No recognised columns.")
        elif shown.empty:
            st.info("No roles match your filters.")
        else:
            st.dataframe(shown[available], hide_index=True, height=height, column_config=column_config, width="stretch")
            csv = shown.to_csv(index=False).encode("utf-8")
            st.download_button(f"⬇️ {dl_label}", data=csv, file_name=dl_name, mime="text/csv", key=key)

    tab_filtered, tab_master, tab_company, tab_scoring, tab_dates = st.tabs([
        f"✅ Filtered matching ({filtered_total})",
        f"📋 Master list ({total})",
        f"🏢 Company insights ({total})",
        f"📊 Scoring details ({total})",
        f"📅 Dates & closing ({total})",
    ])

    with tab_filtered:
        st.markdown(
            f'<div class="filtered-banner">✅ <strong>{filtered_total}</strong> roles matching '
            f'<strong>Match ≥ 60</strong> + <strong>ATS ≥ 70</strong></div>',
            unsafe_allow_html=True,
        )
        _render_table(filtered, full_display, 520, "nz-jobs-filtered-matching.csv", "Download Filtered matching (CSV)", "dl_filtered")

    with tab_master:
        st.markdown(
            f'<div class="filtered-banner master-banner">📋 <strong>{total}</strong> total roles from the last 3 weeks</div>',
            unsafe_allow_html=True,
        )
        _render_table(master, full_display, 560, "nz-jobs-master-all-roles.csv", "Download Master list (CSV)", "dl_master")

    with tab_company:
        st.markdown("**Company size ratings + top companies**")
        size_cols = st.columns(4)
        ratings = master.get("Company Size Rating", pd.Series(dtype="object")).astype(str).replace("", "Not specified").value_counts()
        for col, rating in zip(size_cols, ["Small", "Medium", "Large", "Enterprise"]):
            with col:
                st.metric(rating, int(ratings.get(rating, 0)))
        not_specified = int(ratings.get("Not specified", 0))
        st.caption(f"Not specified: {not_specified} of {total}. Company size extracted from job description text where stated (e.g. '1,000 employees').")

        left, right = st.columns(2)
        with left:
            st.markdown("**Company size rating distribution**")
            if not ratings.empty:
                st.bar_chart(ratings.rename("Roles").rename_axis("Rating"), width="stretch")
            else:
                st.info("No size data.")
        with right:
            st.markdown("**Top hiring companies (matching roles)**")
            company_series = filtered.get("Company", pd.Series(dtype="object")).astype(str)
            company_series = company_series[(company_series.str.strip() != "") & (company_series.str.lower() != "nan")]
            top_companies = company_series.value_counts().head(15)
            if not top_companies.empty:
                st.bar_chart(top_companies.rename("Matching roles").rename_axis("Company"), width="stretch")
            else:
                st.info("No company data.")

        st.markdown("**Companies with matching roles + details**")
        company_table_cols = [
            "Company", "Job Title", "Match Score", "ATS Score", "Recommended Fit",
            "Company Size", "Company Size Rating", "Date Posted", "Date Closing", "Job URL",
        ]
        _render_table(filtered, company_table_cols, 480, "nz-jobs-company-insights.csv", "Download Company insights (CSV)", "dl_company")

    with tab_scoring:
        st.markdown("**Match / ATS scoring breakdown**")
        sc1, sc2, sc3, sc4 = st.columns(4)
        sc1.metric("Average match", f"{avg_match:.0f}")
        sc2.metric("Average ATS", f"{float(ats_vals.mean()) if len(ats_vals) else 0:.0f}")
        sc3.metric("Apply", int((master.get("Recommended Fit", pd.Series(dtype="object")).astype(str) == "Apply").sum()))
        sc4.metric("Consider", int((master.get("Recommended Fit", pd.Series(dtype="object")).astype(str) == "Consider").sum()))

        left, right = st.columns(2)
        with left:
            st.markdown("**Recommended Fit distribution**")
            rec_dist = master.get("Recommended Fit", pd.Series(dtype="object")).astype(str).value_counts()
            if not rec_dist.empty:
                st.bar_chart(rec_dist.rename("Roles").rename_axis("Recommended Fit"), width="stretch")
            else:
                st.info("No scoring data.")
        with right:
            st.markdown("**Top matched skills**")
            skills_col = master.get("Match Skills", pd.Series(dtype="object")).astype(str)
            skill_tokens = []
            for cell in skills_col:
                if cell.strip():
                    skill_tokens.extend(s.strip() for s in cell.split(",") if s.strip())
            if skill_tokens:
                top_skills = pd.Series(skill_tokens).value_counts().head(15)
                st.bar_chart(top_skills.rename("Roles").rename_axis("Skill"), width="stretch")
            else:
                st.info("No matched-skill data.")

        st.markdown("**Top missing skills**")
        missing_col = master.get("Missing Skills", pd.Series(dtype="object")).astype(str)
        missing_tokens = []
        for cell in missing_col:
            if cell.strip():
                missing_tokens.extend(s.strip() for s in cell.split(",") if s.strip())
        if missing_tokens:
            top_missing = pd.Series(missing_tokens).value_counts().head(15)
            st.bar_chart(top_missing.rename("Roles").rename_axis("Missing skill"), width="stretch")
        else:
            st.info("No missing-skill data.")

        scoring_cols = [
            "Company", "Job Title", "Match Score", "ATS Score", "Recommended Fit", "Score Band",
            "Match Skills", "Missing Skills", "Required Missing", "Eligibility", "Seniority",
            "Salary Info", "Flags", "Score Summary", "Job URL",
        ]
        _render_table(master, scoring_cols, 560, "nz-jobs-scoring-details.csv", "Download Scoring details (CSV)", "dl_scoring")

    with tab_dates:
        st.markdown("**Posting date + end date + closing**")
        posting_series = pd.to_datetime(master.get("Date Posted", pd.Series(dtype="object")), errors="coerce").dropna()
        end_series = pd.to_datetime(master.get("Date Closing", pd.Series(dtype="object")), errors="coerce").dropna()

        d1, d2, d3, d4 = st.columns(4)
        d1.metric("Oldest posting", posting_series.min().strftime("%Y-%m-%d") if len(posting_series) else "n/a")
        d2.metric("Newest posting", posting_series.max().strftime("%Y-%m-%d") if len(posting_series) else "n/a")
        d3.metric("Known end dates", int(len(end_series)))
        today = pd.Timestamp.today()
        closing_soon = end_series[(end_series >= today) & (end_series <= today + pd.Timedelta(days=14))]
        d4.metric("Closing in 14 days", int(len(closing_soon)))

        left, right = st.columns(2)
        with left:
            st.markdown("**Jobs by posting week**")
            if len(posting_series):
                weekly = posting_series.dt.to_period("W").value_counts().sort_index()
                weekly.index = weekly.index.astype(str)
                st.bar_chart(weekly.rename("Roles").rename_axis("Posting week"), width="stretch")
            else:
                st.info("No posting dates.")
        with right:
            st.markdown("**Closing / end dates**")
            if len(end_series):
                daily = end_series.dt.to_period("W").value_counts().sort_index()
                daily.index = daily.index.astype(str)
                st.bar_chart(daily.rename("Roles").rename_axis("Closing week"), width="stretch")
            else:
                st.info("No end dates in job listings (common for open-ended ads); scan JD text for 'applications close'.")

        date_cols = [
            "Company", "Job Title", "Match Score", "Recommended Fit",
            "Date Posted", "Date Closing", "Days Since Posted", "Days Until Close",
            "Status", "Job URL",
        ]
        st.markdown("**Closing soon (end date within 14 days)**")
        if len(closing_soon):
            df_master = master.copy()
            df_master["Date Closing"] = pd.to_datetime(df_master["Date Closing"], errors="coerce")
            soon = df_master[df_master["Date Closing"].notna() & (df_master["Date Closing"] <= today + pd.Timedelta(days=14)) & (df_master["Date Closing"] >= today)]
            _render_table(soon, date_cols, 400, "nz-jobs-closing-soon.csv", "Download Closing soon (CSV)", "dl_closing_soon")
        else:
            st.info("No roles with end dates in the next 14 days.")

        st.markdown("**All roles with dates**")
        _render_table(master, date_cols, 560, "nz-jobs-dates.csv", "Download Dates (CSV)", "dl_dates")

    st.caption(
        "Master CVs in `Master CVs/` are read for fit checks. Tracker data is personal and stays local. "
        "Daily workflow scans the previous 3 weeks; Filtered rebuilds automatically."
    )



def render_footer():
    st.markdown("---")
    st.markdown(
        f'<div class="footer-note">Source: OpenJobData · <a href="{DATASET_URL}" target="_blank">openjobdata.com</a> · <a href="{DOCS_URL}" target="_blank">documentation</a></div>',
        unsafe_allow_html=True,
    )


def main():
    inject_custom_css()

    if not DATA_PATH.exists():
        st.error(f"Data file not found: {DATA_PATH}")
        st.stop()

    data_mtime = DATA_PATH.stat().st_mtime
    file_updated_text = format_file_timestamp(data_mtime)

    df = load_data(str(DATA_PATH), data_mtime)
    if df.empty:
        st.warning("No data available.")
        st.stop()

    filters = render_sidebar_filters(df)
    filtered_df = apply_filters(df, filters)
    filtered_df = apply_scores(filtered_df, load_job_hunt_scores())

    render_header()

    tab_overview, tab_market, tab_tracker = st.tabs(["📊 Overview", "🔎 Job Market", "📋 Tracker"])

    with tab_overview:
        render_overview(filtered_df, file_updated_text)

    with tab_market:
        render_explorer(filtered_df)

    with tab_tracker:
        render_tracker()

    render_footer()




if __name__ == "__main__":
    main()
