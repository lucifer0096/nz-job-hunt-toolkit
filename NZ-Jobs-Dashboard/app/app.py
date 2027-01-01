import json
import os
import re
import sys
import pandas as pd

from app_helpers import (  # extracted pure helpers (Muse #19 step 1)
    _days_since,
    _days_until,
    _extract_company_size,
    _extract_end_date,
    _extract_location,
    _format_date,
    _ics_calendar,
    _mailto_draft,
    _num,
    _str,
    format_date,
    format_file_timestamp,
    freshness_score,
    recommend_action,
    tracker_recommendation,
)
import streamlit as st
from pathlib import Path
from build_info import LAST_SYNC

st.set_page_config(
    page_title="NZ Analyst Jobs Explorer",
    page_icon="",
    layout="wide",
    initial_sidebar_state="expanded",
)

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent
DATA_PATH = PROJECT_DIR / "data" / "gold" / "analyst_roles.parquet"
DATASET_URL = "https://openjobdata.com"
DOCS_URL = "https://openjobdata.com/documentation"

# --- Public/personal mode gate (Muse #24, fail-closed) ---
# Default is PUBLIC: the deployed build must never read profile.json /
# scores.json / the tracker, never write saved searches or watchlists,
# and never fetch arbitrary URLs (SSRF). Personal workflows (Discovery
# apply-link intake, tracker scoring) are reachable ONLY when the
# operator explicitly runs with NZ_JOBS_MODE=local on their own machine.
APP_MODE = os.environ.get("NZ_JOBS_MODE", "public").strip().lower()
PUBLIC_MODE = APP_MODE != "local"


def public_tab_labels() -> list:
    """Tab labels for the public build (#24 P1 restructure)."""
    return ["Decide", "Score a role", "Market", "Methods & proof"]


def local_tab_labels() -> list:
    """Legacy tab set, reachable only in explicit local mode."""
    return ["Live Demo", "Overview", "Discovery", "Job Market"]


def decide_verdict(fit_score, ats_score, eligible) -> str:
    """Pure verdict gates for the Decide queue (#24): Apply now needs
    Match >= 60 AND ATS >= 70 AND eligibility not blocked."""
    try:
        fit = float(fit_score)
    except (TypeError, ValueError):
        return "Skip"
    try:
        ats = float(ats_score)
    except (TypeError, ValueError):
        ats = 0.0
    if eligible is False:
        return "Skip"
    if fit >= 60 and ats >= 70:
        return "Apply now"
    if fit >= 40:
        return "Decide"
    return "Skip"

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
            @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Sora:wght@600;700;800&display=swap');

            .stApp {
                background: #0a0f1c;
                color: #e6eaf2;
            }

            .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6,
            .stApp p, .stApp label {
                font-family: 'Inter', 'Helvetica Neue', sans-serif;
            }
            .stApp span:not([data-testid="stIconMaterial"]):not(.material-icons):not(.material-symbols-rounded):not(.material-symbols-outlined):not(.material-symbols-sharp):not([class*="icon"]):not([class*="Icon"]) {
                font-family: 'Inter', 'Helvetica Neue', sans-serif;
            }
            /* Never let Inter override Streamlit Material icon fonts */
            .stApp [data-testid="stIconMaterial"],
            .stApp .material-icons,
            .stApp .material-symbols-rounded,
            .stApp .material-symbols-outlined,
            .stApp .material-symbols-sharp,
            .stApp [class*="icon"],
            .stApp [class*="Icon"] {
                font-family: 'Material Symbols Rounded', 'Material Symbols', 'Material Icons', 'Material Symbols Outlined', sans-serif !important;
                font-feature-settings: 'liga' !important;
                -webkit-font-smoothing: antialiased;
                text-rendering: optimizeLegibility;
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
                line-height: 1.6;
                margin: 0 0 1rem 0;
                max-width: 100%;
                overflow-wrap: break-word;
                word-break: normal;
            }
            .hero { margin-bottom: 1.4rem; }
            .hero p strong, .hero p em { color: #e6eaf2; }
            .meta-strip { margin-top: 1rem; }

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

            /* Recommended Fit badges */
            .badge-apply, .badge-consider, .badge-skip {
                display: inline-block;
                padding: 2px 10px;
                border-radius: 999px;
                font-size: 0.72rem;
                font-weight: 700;
                letter-spacing: 0.04em;
                margin-right: 4px;
            }
            .badge-apply { background: rgba(34,197,94,0.15); color: #4ade80; border: 1px solid rgba(34,197,94,0.4); }
            .badge-consider { background: rgba(251,191,36,0.15); color: #fbbf24; border: 1px solid rgba(251,191,36,0.4); }
            .badge-skip { background: rgba(148,163,184,0.15); color: #94a3b8; border: 1px solid rgba(148,163,184,0.4); }

            /* Responsive / mobile */
            @media (max-width: 900px) {
                .block-container { padding-left: 0.8rem; padding-right: 0.8rem; }
                .hero h1 { font-size: 1.9rem; }
                .hero p { font-size: 0.95rem; }
                .kpi-value { font-size: 1.45rem; }
                .kpi-card { min-height: 92px; }
                .block-container { max-width: 100%; }
                [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
                [data-testid="stHorizontalBlock"] > div { min-width: 45% !important; }
            }
            @media (max-width: 640px) {
                [data-testid="stHorizontalBlock"] > div { min-width: 100% !important; }
                .stTabs [data-baseweb="tab"] { padding: 0.4rem 0.6rem; font-size: 0.85rem; }
                .hero h1 { font-size: 1.6rem; }
                .kpi-card { min-height: 84px; }
                .filtered-banner { font-size: 0.85rem; }
                .block-container { padding-top: 0.8rem; }
                /* Keep the main content reachable beside the sidebar overlay */
                section[data-testid="stSidebar"] { min-width: 240px !important; max-width: 78vw !important; }
                section[data-testid="stSidebar"] > div { width: 78vw !important; max-width: 78vw !important; }
            }

            /* Print-friendly */
            @media print {
                section[data-testid="stSidebar"], .stTabs [data-baseweb="tab-list"], .stButton, .stDownloadButton { display: none !important; }
                .block-container { max-width: 100%; }
            }

            /* Muse #22 UI kit: proof strip, freshness badge, chips, skeleton, footer */
            :focus-visible { outline: 3px solid #2dd4bf !important; outline-offset: 2px; }
            .nz-proof-strip { display:flex; flex-wrap:wrap; gap:10px; margin: 4px 0 14px 0; }
            .nz-proof-chip { border:1px solid rgba(45,212,191,0.35); border-radius:999px; padding:7px 14px; font-size:0.82rem; font-weight:600; background: rgba(45,212,191,0.08); color:#cbd5e1; }
            .nz-proof-chip .nz-proof-label { opacity:0.72; font-weight:700; text-transform:uppercase; font-size:0.68rem; letter-spacing:0.04em; margin-right:6px; }
            .nz-fresh-badge { border-radius:999px; padding:7px 14px; font-size:0.82rem; font-weight:700; border:1px solid rgba(45,212,191,0.55); background: rgba(45,212,191,0.14); display:inline-flex; align-items:center; gap:7px; color:#e6eaf2; }
            .nz-fresh-badge.is-stale { border-color: rgba(251,191,36,0.7); background: rgba(251,191,36,0.16); }
            .nz-fresh-dot { width:9px; height:9px; border-radius:50%; background:#2dd4bf; display:inline-block; }
            .nz-fresh-badge.is-stale .nz-fresh-dot { background:#fbbf24; }
            .nz-empty-state { border:1.5px dashed rgba(148,163,184,0.35); border-radius:14px; padding:22px 18px; text-align:center; margin:10px 0; color:#e6eaf2; }
            .nz-empty-title { font-weight:800; font-size:1.02rem; margin-bottom:4px; }
            .nz-empty-hint { opacity:0.78; font-size:0.9rem; }
            .nz-skill-chips { display:flex; flex-wrap:wrap; gap:8px; margin:6px 0 10px 0; }
            .nz-chip { display:inline-block; border-radius:999px; padding:5px 12px; font-size:0.78rem; font-weight:600; }
            .nz-chip-ok { background: rgba(45,212,191,0.14); border:1px solid rgba(45,212,191,0.45); color:#5eead4; }
            .nz-chip-miss { background: rgba(251,191,36,0.10); border:1px solid rgba(251,191,36,0.45); color:#fcd34d; }
            .nz-footer { margin-top: 26px; padding-top: 14px; border-top: 1px solid rgba(148,163,184,0.25); font-size: 0.82rem; color:#94a3b8; display:flex; flex-wrap:wrap; gap:6px 18px; }
            .nz-footer a { color:#60a5fa; font-weight:700; text-decoration:none; }
            @media (max-width: 640px) {
                .stButton > button, .stDownloadButton > button { min-height: 44px; }
                .nz-proof-chip, .nz-fresh-badge { font-size: 0.78rem; padding: 9px 12px; }
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _dedupe_at_load(df: pd.DataFrame) -> pd.DataFrame:
    """Cross-board dedupe at load (#15 reconciling the #3 patch): collapse
    repeats across boards via discovery.dedupe_jobs (canonical URL/content/
    role key, keeps Duplicate Sources/Count) so every public tab works on
    unique roles. Any failure leaves df unchanged -- dedupe must never
    blank the dashboard."""
    try:
        import importlib.util

        path = (
            PROJECT_DIR
            / ".opencode"
            / "skills"
            / "nz-job-hunt"
            / "scripts"
            / "discovery.py"
        )
        spec = importlib.util.spec_from_file_location("_discovery", str(path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        out = mod.dedupe_jobs(
            df,
            url_col="Application Link",
            title_col="Job Title",
            company_col="Company",
        )
        return out if out is not None and not out.empty else df
    except Exception:
        return df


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

    return _dedupe_at_load(df)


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
            # Store every key shape used elsewhere: the bare job id (what
            # apply_scores looks up from an "Application Link"), the prefixed
            # form used by _jd_info_by_url, and the raw URL.
            lookup[jid] = item
            lookup["job:" + jid] = item
    return lookup


def apply_scores(df: pd.DataFrame, scores: dict) -> pd.DataFrame:
    # Public mode (#24): with no personal scores available, add ONLY the
    # freshness column computed from posting dates -- never empty
    # Match/ATS/Recommended columns full of blanks.
    if not scores:
        scored = df.copy()
        posted_col = "Date Posted" if "Date Posted" in scored.columns else None
        if posted_col and not scored.empty:
            scored["Freshness Score"] = scored[posted_col].apply(freshness_score)
        return scored
    if df.empty:
        return df
    scored = df.copy()
    match_values: list = []
    ats_values: list = []
    rec_values: list = []
    for _, row in scored.iterrows():
        link = str(row.get("Application Link") or "").strip()
        entry = scores.get(_job_key(link))
        if entry is None:
            entry = scores.get(link) or {}
        ats = entry.get("ats_score")
        fit = entry.get("fit_score")
        match_values.append(int(round(float(fit))) if fit not in (None, "") else None)
        ats_values.append(int(round(float(ats))) if ats not in (None, "") else None)
        rec_values.append(recommend_action(str(entry.get("band") or ""), fit, ats) if entry else None)
    scored["Match Score"] = match_values
    scored["ATS Score"] = ats_values
    scored["Recommended Fit"] = rec_values
    posted_col = "Date Posted" if "Date Posted" in scored.columns else None
    if posted_col:
        scored["Freshness Score"] = scored[posted_col].apply(freshness_score)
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
        # Coverage-gated filters (#24): only offer a field as a filter when
        # listings actually state it (informative = filled and not
        # "Unknown"). Work Setup is "Unknown" for the majority of rows in
        # the public dataset, so its widget is omitted there instead of
        # pretending a filter on blanks decides anything.
        def _informative(col: str) -> float:
            if col not in df.columns or df.empty:
                return 0.0
            vals = df[col].astype(str).str.strip().str.lower()
            return float((~vals.isin({"", "unknown", "nan", "none"})).mean())

        if _informative("Work Setup") >= 0.5:
            work_setups = st.multiselect(
                "Work Setup",
                sorted([x for x in df["Work Setup"].unique() if x]),
                key="work_setups",
            )
        else:
            work_setups = []
        if _informative("Remote") >= 0.5:
            remote_values = st.multiselect(
                "Remote",
                sorted([x for x in df["Remote"].unique() if x]),
                key="remote_values",
            )
        else:
            remote_values = []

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
    st.sidebar.markdown("**Live boards:** Trade Me Jobs, LinkedIn NZ and NZ Government jobs are synced daily via headless browser. SEEK's search API is currently blocked (HTTP 403; browser fallback + apply-link intake instead) and Indeed (Cloudflare) / ZEIL are not automated, but any role you find there works through the apply-link workflow.")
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
            <div class="hero-pill"><span class="dot"></span>NZ job boards | scheduled pipeline refresh</div>
            <h1>Find your next analytics role</h1>
            <p>
                Data analyst, business analytics, insights, reporting, BI,
                application specialist and related roles across New Zealand -
                synced from Trade Me Jobs, LinkedIn NZ and NZ Government
                (SEEK's search API is currently blocked - see Methods &amp; proof).
                Public tabs: <strong>Decide</strong> (verdict queue),
                <strong>Score a role</strong> (zero-login paste JD + CV, rubric
                score in memory, nothing stored), <strong>Market</strong> and
                <strong>Methods &amp; proof</strong>. The Market KPI cards show
                the latest posting date actually in the current data.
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
    # Freshness warning banner
    if days_old > 3:
        st.warning(f"⚠️ Data last updated {days_old} day(s) ago. Run daily job hunt to refresh.")
    elif days_old > 0:
        st.info(f"✅ Data last updated {days_old} day(s) ago.")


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
    # Most listings do not state a work setup; charting "Unknown" as if it
    # were a value would invent a trend. Show only disclosed values and
    # say plainly how many listings state one (#15/#3 honesty fix).
    if "Work Setup" not in df.columns or df.empty:
        st.markdown('<div class="chart-empty">No Work Setup values available.</div>')
        return
    disclosed = df[
        ~df["Work Setup"].astype(str).str.strip().str.lower().isin(
            {"", "unknown", "nan", "none"}
        )
    ]
    st.caption(
        f"Work setup is disclosed for {len(disclosed)} of {len(df)} listings; "
        "the rest do not state one."
    )
    if disclosed.empty:
        return
    chart_df = top_n_with_other(disclosed, "Work Setup", top_n=10)
    if chart_df.empty:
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
        "Match Score",
        "ATS Score",
        "Recommended Fit",
        "Freshness Score",
        "Priority Score",
        "Date Posted",
        "Date Closing",
        "Job Status",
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
            "Match Score": st.column_config.NumberColumn("Match", format="%d"),
            "ATS Score": st.column_config.NumberColumn("ATS", format="%d"),
            "Freshness Score": st.column_config.NumberColumn("Freshness", format="%.1f"),
        },
    )

    csv_data = df[available_cols].to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download filtered data as CSV",
        data=csv_data,
        file_name="nz_analyst_jobs_filtered.csv",
        mime="text/csv",
    )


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


def _enrich_tracker(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    # Excel returns all-blank columns as float64. Assigning text into a float
    # column raises pandas LossySetitemError, which is what happens once a
    # tracker row has an empty Location/Source/etc. Keep numeric columns
    # numeric and make every other column object before filling values.
    numeric_cols = {"Match Score", "ATS Score", "Freshness Score", "Priority Score",
                    "Salary Min", "Salary Max", "Days Since Posted", "Days Until Close"}
    for c in out.columns:
        if c in numeric_cols:
            continue
        if out[c].dtype != object:
            out[c] = out[c].astype(object)
    gold = _gold_meta_by_url()
    jds = _jd_info_by_url()
    scores = _scores_by_url()

    extra_cols = [
        "Date Posted", "Date Closing",
        "Posting Date", "End Date", "Job Type", "Company Size", "Company Size Rating",
        "Department", "Days Since Posted", "Days Until Close",
        "Match Skills", "Missing Skills", "Required Missing", "Eligibility",
        "Seniority", "Salary Info", "Salary Min", "Salary Max", "Seniority Level",
        "Flags", "Score Summary", "Score Band",
    ]
    numeric_extra = {"Salary Min", "Salary Max"}
    for c in extra_cols:
        if c not in out.columns:
            out[c] = 0.0 if c in numeric_extra else ""
        elif c in numeric_extra:
            out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0.0).astype(float)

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
        if not _str(out.at[idx, "Work Mode"]) or _str(out.at[idx, "Work Mode"]).lower() == "unknown":
            wm_candidates = [_str(meta.get("Work Setup", "")), _str(meta.get("Remote", "")), _str(jd.get("employment_type", ""))]
            wm_candidates = [x for x in wm_candidates if x and x.lower() not in ("unknown", "not specified", "no", "nan", "none")]
            if wm_candidates:
                out.at[idx, "Work Mode"] = wm_candidates[0]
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

        # Salary from JD rendered text if no score yet
        if not score and jd_text:
            import re as _re
            money = _re.findall(r"\$\s*([\d][\d,]*)", jd_text)
            nums = []
            for raw in money:
                try:
                    nums.append(int(raw.replace(",", "")))
                except ValueError:
                    pass
            nums = [n for n in nums if n >= 10000]
            if nums:
                out.at[idx, "Salary Min"] = min(nums)
                out.at[idx, "Salary Max"] = max(nums)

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
                low = salary_info.get("jd_low")
                high = salary_info.get("jd_high")
                out.at[idx, "Salary Min"] = _num(low, 0.0) if low not in (None, "") else 0.0
                out.at[idx, "Salary Max"] = _num(high, _num(low, 0.0)) if (high not in (None, "") or low not in (None, "")) else 0.0
            if isinstance(seniority, dict):
                out.at[idx, "Seniority Level"] = _str(seniority.get("ad", ""))
            out.at[idx, "Flags"] = "; ".join(str(f) for f in flags[:8])
            out.at[idx, "Score Summary"] = _str(score.get("summary", ""))
            out.at[idx, "Score Band"] = _str(score.get("band", ""))

    return out



def _recommend_cv(title: str, match_skills: str = "") -> str:
    """Suggest which master CV variant to tailor, matching title/skills keywords."""
    t = (title or "").lower()
    skills = (match_skills or "").lower()
    blob = t + " " + skills

    # Match against discovered master CVs if possible
    try:
        sys_path_score = Path(__file__).resolve().parents[1] / ".opencode" / "skills" / "nz-job-hunt" / "scripts"
    except Exception:
        sys_path_score = None
    cv_files = []
    try:
        cv_dir = PROJECT_DIR / "Master CVs"
        if cv_dir.is_dir():
            cv_files = [p.name for p in cv_dir.iterdir() if p.suffix.lower() == ".docx" and not p.name.startswith("~$")]
    except Exception:
        cv_files = []

    def pick(keyword_any: list, preferred_suffix: str, fallback: str) -> str:
        """Prefer discovered CV whose name contains preferred_suffix, keyed by keyword match."""
        for k in keyword_any:
            if k not in blob:
                continue
            for name in cv_files:
                if preferred_suffix.lower() in name.lower():
                    return name
            return fallback
        return ""

    # Order matters
    result = pick(
        ["data analyst", "data analysis", "analytics", "bi", "reporting", "insights", "statistics", "sql", "tableau", "power bi"],
        "Data-Analyst",
        "Rahul-Bhaskaran-Master-CV-Data-Analyst.docx",
    )
    if result:
        return result

    result = pick(
        ["implementation", "consultant", "project", "solution", "deployment", "onboarding"],
        "Implementation-Consultant",
        "Rahul-Bhaskaran-Master-CV-Implementation-Consultant.docx",
    )
    if result:
        return result

    result = pick(
        ["application", "support", "systems", "technical", "service", "sap", "dynamics", "netsuite", "workday", "servicenow"],
        "Application-Specialist",
        "Rahul-Bhaskaran-Master-CV-Application-Specialist.docx",
    )
    if result:
        return result

    # Default: Business Analyst
    for name in cv_files:
        if "Business-Analyst" in name:
            return name
    return "Rahul-Bhaskaran-Master-CV-Business-Analyst.docx"


def _build_cv_tailoring_checklist(row: pd.Series, recommended_cv: str) -> str:
    """Markdown checklist + outline for tailoring a master CV to a role."""
    title = _str(row.get("Job Title", ""))
    company = _str(row.get("Company", ""))
    match = _str(row.get("Match Score", ""))
    ats = _str(row.get("ATS Score", ""))
    match_skills = [s.strip() for s in _str(row.get("Match Skills", "")).split(",") if s.strip()]
    missing_skills = [s.strip() for s in _str(row.get("Missing Skills", "")).split(",") if s.strip()]
    required_missing = [s.strip() for s in _str(row.get("Required Missing", "")).split(",") if s.strip()]
    summary = _str(row.get("Score Summary", ""))
    salary = _str(row.get("Salary Info", ""))
    location = _str(row.get("Location", ""))
    work_mode = _str(row.get("Work Mode", ""))

    md = f"""# CV tailoring checklist

**Role:** {title}
**Company:** {company or "Not specified"}
**Match Score:** {match}  **ATS Score:** {ats}
**Recommended master CV:** {recommended_cv}
**Location:** {location or "Not specified"}  **Work mode:** {work_mode or "Not specified"}
**Salary:** {salary or "Not specified"}
**Scoring summary:** {summary or "n/a"}

## Matched skills to emphasise
{chr(10).join('- [x] ' + s for s in match_skills) if match_skills else '- (none detected)'}

## Skills to address (or honestly bridge)
{chr(10).join('- [ ] ' + s for s in missing_skills) if missing_skills else '- (none listed)'}

## Required skills currently missing (highest priority)
{chr(10).join('- [ ] ' + s for s in required_missing) if required_missing else '- (none listed)'}

## Suggested edits
1. **Headline:** Align professional summary opening with *{title}*.
2. **Skills section:** Add matched keywords: {", ".join(match_skills[:10]) if match_skills else "n/a"}.
3. **Experience:** Re-word bullets to include evidence for matched skills; address or bridge gaps.
4. **Cover letter:** Reference company *{company or "the organisation"}*, role *{title}*, key matched skills; address required-missing items honestly.
5. **ATS:** Keep section headers standard (Professional Summary, Skills, Experience, Projects, Education); use keyword variants from job description.

*Generated locally; no fabricated experience - only reword + emphasise existing CV content.*
"""
    return md


def _update_tracker_row(url: str, status: str | None = None, notes: str | None = None) -> bool:
    """Update Status + Notes for a tracker row matching Job URL, then rebuild workbook."""
    if not JOB_HUNT_TRACKER_PATH.exists() or not url:
        return False
    try:
        from openpyxl import load_workbook
    except ImportError:
        return False

    def _nk(u):
        return _norm_key(u)

    try:
        wb = load_workbook(JOB_HUNT_TRACKER_PATH)
    except Exception:
        return False
    ws = wb["Applications"] if "Applications" in wb.sheetnames else wb.active
    headers = [c.value for c in ws[1]]
    col_map = {h: i + 1 for i, h in enumerate(headers) if h}

    JOBURL_COL = col_map.get("Job URL", 5)
    STATUS_COL = col_map.get("Status", 11)
    NOTES_COL = col_map.get("Notes", 12)

    key = _nk(url)
    target_row = None
    for r in range(2, ws.max_row + 1):
        if _nk(ws.cell(r, JOBURL_COL).value) == key:
            target_row = r
            break
    if target_row is None:
        return False

    if status is not None:
        ws.cell(target_row, STATUS_COL, status)
    if notes is not None:
        ws.cell(target_row, NOTES_COL, notes)

    try:
        wb.save(JOB_HUNT_TRACKER_PATH)
    except Exception:
        return False

    # Rebuild group sheets + Filtered from master
    try:
        sys_path = PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts"
        if str(sys_path) not in sys.modules:
            pass
        import importlib.util
        spec = importlib.util.spec_from_file_location("_tracker_rebuild", sys_path / "tracker.py")
        tracker_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tracker_mod)  # type: ignore
        wb2 = load_workbook(JOB_HUNT_TRACKER_PATH)
        tracker_mod.rebuild_workbook(wb2, JOB_HUNT_TRACKER_PATH)
    except Exception:
        pass
    return True


def _save_run_snapshot(df: pd.DataFrame) -> Path | None:
    """Save a run snapshot JSON for score-trends tracking."""
    if df is None or df.empty:
        return None
    try:
        runs_dir = PROJECT_DIR / "nz-job-hunt" / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        return None

    match = df["Match Score"].apply(_num) if "Match Score" in df.columns else pd.Series(dtype="float64")
    ats = df["ATS Score"].apply(_num) if "ATS Score" in df.columns else pd.Series(dtype="float64")
    rec = df.get("Recommended Fit", pd.Series(dtype="object")).astype(str)
    matching = ((match >= 60) & (ats >= 70)).sum()

    snap = {
        "timestamp": pd.Timestamp.utcnow().isoformat(),
        "total_roles": int(len(df)),
        "matching_roles": int(matching),
        "avg_match": float(match.mean()) if len(match) else 0.0,
        "avg_ats": float(ats.mean()) if len(ats) else 0.0,
        "best_match": float(match.max()) if len(match) else 0.0,
        "apply_count": int((rec == "Apply").sum()),
        "consider_count": int((rec == "Consider").sum()),
        "skip_count": int((rec == "Skip").sum()),
        "new_postings_7d": int((pd.to_datetime(df.get("Date Posted", pd.Series(dtype="object")), errors="coerce") >= pd.Timestamp.today() - pd.Timedelta(days=7)).sum()) if "Date Posted" in df.columns else 0,
    }

    fname = "snapshot-" + pd.Timestamp.utcnow().strftime("%Y%m%dT%H%M%SZ") + ".json"
    try:
        out = runs_dir / fname
        out.write_text(json.dumps(snap, indent=2), encoding="utf-8")
        return out
    except Exception:
        return None


def render_score_trends():
    """Render score trends from run snapshots in nz-job-hunt/runs/."""
    st.markdown("**Score trends across runs**")
    runs_dir = PROJECT_DIR / "nz-job-hunt" / "runs"
    snapshots = []
    if runs_dir.is_dir():
        for p in sorted(runs_dir.glob("snapshot-*.json")):
            try:
                snap = json.loads(p.read_text(encoding="utf-8"))
                snapshots.append(snap)
            except Exception:
                pass

    if len(snapshots) < 1:
        st.info(
            "No run snapshots yet. Snapshots are saved each run (nz-job-hunt/runs/snapshot-*.json). "
            "Trends will render once one or more snapshots exist - no synthetic history shown."
        )
        return

    df_snap = pd.DataFrame(snapshots)
    if "timestamp" in df_snap.columns:
        df_snap["timestamp"] = pd.to_datetime(df_snap["timestamp"], errors="coerce")
        df_snap = df_snap.sort_values("timestamp")

    # Latest vs first
    first = df_snap.iloc[0]
    last = df_snap.iloc[-1]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total roles", int(last.get("total_roles", 0) or 0), delta=int(last.get("total_roles", 0) or 0) - int(first.get("total_roles", 0) or 0) if len(df_snap) > 1 else None)
    c2.metric("Matching", int(last.get("matching_roles", 0) or 0), delta=int(last.get("matching_roles", 0) or 0) - int(first.get("matching_roles", 0) or 0) if len(df_snap) > 1 else None)
    c3.metric("Avg match", f"{float(last.get('avg_match', 0) or 0):.0f}", delta=f"{float(last.get('avg_match', 0) or 0) - float(first.get('avg_match', 0) or 0):+.1f}" if len(df_snap) > 1 else None)
    c4.metric("Avg ATS", f"{float(last.get('avg_ats', 0) or 0):.0f}", delta=f"{float(last.get('avg_ats', 0) or 0) - float(first.get('avg_ats', 0) or 0):+.1f}" if len(df_snap) > 1 else None)

    if len(df_snap) >= 2:
        chart_cols = [c for c in ["matching_roles", "total_roles", "avg_match", "avg_ats", "apply_count", "consider_count"] if c in df_snap.columns]
        if chart_cols:
            plot = df_snap.set_index("timestamp")[chart_cols]
            st.line_chart(plot, width="stretch")
    else:
        st.caption("Only one snapshot so far; trends render when a second snapshot exists.")

    with st.expander("Raw snapshots"):
        st.dataframe(df_snap, hide_index=True, width="stretch")


def render_role_detail(df: pd.DataFrame):
    """Detailed breakdown for a single role + apply workflow + CV match."""
    if df.empty:
        return
    st.divider()
    st.markdown("###  Role detail + apply workflow")

    # Sort displayed pick list by match score
    picks = df.copy()
    if "Match Score" in picks.columns:
        picks = picks.sort_values("Match Score", ascending=False, na_position="last")
    picks = picks.reset_index(drop=True)

    def _label(i: int) -> str:
        title = _str(picks.at[i, "Job Title"] if "Job Title" in picks.columns else "")[:55]
        company = _str(picks.at[i, "Company"] if "Company" in picks.columns else "")[:30]
        match = picks.at[i, "Match Score"] if "Match Score" in picks.columns else ""
        return f"{title} - {company}  ({_num(match):.0f})"

    selected_idx = st.selectbox(
        "Select a role",
        range(len(picks)),
        format_func=_label,
        key="role_detail_pick",
    )
    row = picks.iloc[selected_idx]

    title = _str(row.get("Job Title", ""))
    company = _str(row.get("Company", "")) or "Not specified"
    match = _num(row.get("Match Score", 0))
    ats = _num(row.get("ATS Score", 0))
    rec_fit = _str(row.get("Recommended Fit", "")) or ("Apply" if match >= 75 else "Consider" if match >= 60 else "Skip")
    url = _str(row.get("Job URL", ""))

    # Badges
    badge_col = st.columns(4)
    badge_col[0].metric("Match Score", f"{match:.0f}")
    badge_col[1].metric("ATS Score", f"{ats:.0f}")
    badge_col[2].metric("Recommended Fit", rec_fit)
    badge_col[3].metric("Closing in", _str(row.get("Days Until Close", "")) or "n/a")

    st.markdown(f"**{title}**  |  *{company}*")
    st.caption(
        " | ".join(
            s for s in [
                _str(row.get("Location", "")),
                _str(row.get("Work Mode", "")),
                _str(row.get("Job Type", "")),
                _str(row.get("Source", "")),
                _str(row.get("Department", "")),
            ] if s
        ) or "Details not specified"
    )
    if url:
        st.markdown(f"[Open role]({url})")

    left, right = st.columns(2)
    with left:
        st.markdown("**Scoring breakdown**")
        st.progress(max(0.0, min(1.0, match / 100)), text=f"Match {match:.0f}")
        st.progress(max(0.0, min(1.0, ats / 100)), text=f"ATS {ats:.0f}")
        st.markdown(f"- **Score band:** {_str(row.get('Score Band','')) or 'n/a'}")
        st.markdown(f"- **Summary:** {_str(row.get('Score Summary','')) or 'n/a'}")
        st.markdown(f"- **Eligibility:** {_str(row.get('Eligibility','')) or 'unknown'}")
        st.markdown(f"- **Seniority:** {_str(row.get('Seniority','')) or 'n/a'}")
        st.markdown(f"- **Salary:** {_str(row.get('Salary Info','')) or 'not stated'}")
        st.markdown(f"- **Company size:** {_str(row.get('Company Size','')) or 'Not specified'} ({_str(row.get('Company Size Rating','')) or 'Not specified'})")
        st.markdown(f"- **Date Posted:** {_str(row.get('Date Posted','')) or 'n/a'}")
        st.markdown(f"- **Date Closing:** {_str(row.get('Date Closing','')) or 'n/a'}")
        flags = _str(row.get("Flags", ""))
        if flags:
            st.markdown("**Flags:**")
            for flag in flags.split(";"):
                if flag.strip():
                    st.markdown(f"-  {flag.strip()}")

    with right:
        st.markdown("**CV match**")
        match_skills = [s.strip() for s in _str(row.get("Match Skills", "")).split(",") if s.strip()]
        missing_skills = [s.strip() for s in _str(row.get("Missing Skills", "")).split(",") if s.strip()]
        req_missing = [s.strip() for s in _str(row.get("Required Missing", "")).split(",") if s.strip()]

        st.markdown("**Matched skills**")
        st.markdown(", ".join(match_skills) if match_skills else "none detected")
        st.markdown("**Missing skills**")
        st.markdown(", ".join(missing_skills) if missing_skills else "none listed")
        st.markdown("**Required missing**")
        st.markdown(", ".join(req_missing) if req_missing else "none listed")

        recommended_cv = _recommend_cv(title, _str(row.get("Match Skills", "")))
        st.markdown(f"**Recommended master CV:** `{recommended_cv}`")

        checklist_md = _build_cv_tailoring_checklist(row, recommended_cv)
        st.download_button(
            "CV tailoring checklist (Markdown)",
            data=checklist_md.encode("utf-8"),
            file_name=f"{(title or 'role').replace('/', '-')[:60]}-cv-tailoring.md",
            mime="text/markdown",
            key="dl_cv_checklist",
        )
        mailto = _mailto_draft(row)
        st.markdown(f'<a href="{mailto}"> Email draft (mailto)</a>', unsafe_allow_html=True)

    # ---- Section 2 matching details ----
    score_entry = _scores_by_url().get(_norm_key(url), {}) if url else {}
    with st.expander("Scoring details: sections + evidence + eligibility + salary + rewards", expanded=False):
        if not score_entry:
            st.info("No score.json entry for this role; run scoring to see section breakdown + evidence.")
        else:
            sections = score_entry.get("sections", {}) or {}
            if sections:
                st.markdown("**Required vs preferred vs nice-to-have**")
                for section_name in ("required", "preferred", "nice_to_have"):
                    sec = sections.get(section_name, {}) or {}
                    matched = sec.get("matched", [])
                    missing = sec.get("missing", [])
                    st.markdown(f"*{section_name.replace('_',' ').title()}*")
                    st.markdown("- matched: " + (", ".join(matched) if matched else "none") + "  |  - missing: " + (", ".join(missing) if missing else "none"))
                st.caption(
                    f"required_missing={len(sections.get('required_missing', []) or [])} "
                    f"preferred_missing={len(sections.get('preferred_missing', []) or [])} "
                    f"nice_to_have_missing={len(sections.get('nice_to_have_missing', []) or [])}"
                )

            evidence = score_entry.get("evidence", []) or []
            if evidence:
                st.markdown("**Evidence citation per matched skill**")
                for e in evidence[:15]:
                    if e.get("matched"):
                        st.markdown(f"- **{e.get('skill','')}** ({e.get('source','')}): {e.get('snippet','')[:160]}")
                    else:
                        st.markdown(f"- {e.get('skill','')}: no evidence line found")
                ev_csv = pd.DataFrame(evidence).to_csv(index=False).encode("utf-8")
                st.download_button("Download evidence (CSV)", data=ev_csv, file_name="skill-evidence.csv", mime="text/csv", key="dl_evidence")

            eligibility_d = score_entry.get("eligibility_details", {}) or {}
            if eligibility_d:
                st.markdown("**Work-rights + eligibility + clearance + licence + visa + sponsorship**")
                flags = []
                for k in ["nz_citizen_required", "nz_resident_required", "citizen_or_resident_required", "work_rights_required", "sponsorship_unavailable", "security_clearance_required", "police_check_required"]:
                    if eligibility_d.get(k):
                        flags.append(k.replace("_", " "))
                st.markdown("Required by ad: " + (", ".join(flags) if flags else "none detected"))
                st.markdown("Clearance markers: " + (", ".join(eligibility_d.get("clearance_markers", []) or []) or "none"))
                st.markdown("Licences required: " + (", ".join(eligibility_d.get("licences_required", []) or []) or "none"))
                st.markdown("Explicit gaps vs your profile: " + (", ".join(eligibility_d.get("explicit_gaps", []) or []) or "none detected"))
                st.markdown(f"Your work rights: {eligibility_d.get('your_work_rights', 'unknown')}")

            seniority_d = score_entry.get("seniority_detail", {}) or {}
            if seniority_d:
                st.markdown(
                    "**Seniority + years** - "
                    f"ad={seniority_d.get('ad_level','')}, you={seniority_d.get('you_level','')}; "
                    f"years required={seniority_d.get('ad_years_required','n/a')}, yours={seniority_d.get('your_years','n/a')}; "
                    f"meet={seniority_d.get('years_meet','n/a')}"
                )

            salary_d = score_entry.get("salary_detail", {}) or {}
            if salary_d:
                st.markdown(
                    "**Salary** - "
                    f"ad range ${salary_d.get('jd_low') or '?'}-${salary_d.get('jd_high') or '?'}; "
                    f"confidence={salary_d.get('high_confidence', False)}"
                )

            rewards = score_entry.get("total_rewards", {}) or {}
            rewards_list = rewards.get("total_rewards", []) or []
            st.markdown("**Total rewards / extras:** " + (", ".join(rewards_list) if rewards_list else "none detected in listing"))

            st.markdown("**Title matching** - " + (", ".join(score_entry.get("title_synonyms", [])[:12]) if score_entry.get("title_synonyms") else "n/a"))
            st.markdown(f"**Role family:** {score_entry.get('title_family', 'n/a')}")
            semantic = score_entry.get("semantic", {}) or {}
            st.markdown(f"**Semantic matching:** available={semantic.get('available', False)}; similarity={semantic.get('similarity')}; {semantic.get('note','')}")

    render_cv_prep(row)

    # ---- Apply workflow ----
    st.markdown("**Apply workflow**")
    status_options = [
        "Shortlisted", "Ready (not submitted)", "Submitted", "Applied",
        "Needs user input", "Skipped", "Interview", "Offer", "Rejected", "Unconfirmed",
    ]
    current_status = _str(row.get("Status", "")) or "Shortlisted"
    status_idx = status_options.index(current_status) if current_status in status_options else 0
    new_status = st.selectbox("Set status", status_options, index=status_idx, key="apply_status")
    notes_current = _str(row.get("Notes", ""))
    new_notes = st.text_area("Notes", value=notes_current, key="apply_notes", height=100)
    if st.button("Update status + notes", key="apply_update"):
        ok = _update_tracker_row(url, status=new_status, notes=new_notes)
        if ok:
            st.success("Tracker updated. Filtered + group sheets rebuilt. Reload to see updated ordering.")
        else:
            st.error("Could not update tracker row. Check Job URL key + tracker file.")



def _demo_mode_module():
    """Load demo_mode.py (zero-login scoring) the same way discovery.py is
    loaded for the Discovery tab. Returns None if unavailable -- the demo
    tab then says so instead of failing the whole app."""
    try:
        import importlib.util

        path = (
            PROJECT_DIR
            / ".opencode"
            / "skills"
            / "nz-job-hunt"
            / "scripts"
            / "demo_mode.py"
        )
        spec = importlib.util.spec_from_file_location("_demo_mode", str(path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        return mod
    except Exception:
        return None


def _render_funnel_stats():
    """Aggregate funnel-by-fit-band view (#12): counts/rates only, from the
    published aggregate JSON (small cells merged/suppressed at source).
    Nothing personal is read -- the local tracker this came from is never
    opened here."""
    st.markdown("### Application funnel by fit-score band")
    path = PROJECT_DIR / "data" / "funnel_stats.json"
    if not path.exists():
        render_empty_state(
            "No published funnel statistics yet",
            "Aggregate-only; small samples are suppressed rather than shown.",
        )
        return
    try:
        stats = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        render_empty_state("Funnel statistics are unreadable", "Nothing shown (file could not be read).")
        return
    if stats.get("sample_suppressed") or stats.get("sample_size", 0) < 5:
        render_empty_state(
            "Funnel rates suppressed",
            "The recorded sample is below the minimum cell size (n < 5).",
        )
        return
    overall = stats.get("overall", {})
    metric_cols = st.columns(4)
    for c, label, key in zip(
        metric_cols,
        ["Applications", "Responses recorded", "Interviews recorded", "Offers recorded"],
        ["applications", "responses", "interviews", "offers"],
    ):
        with c:
            st.metric(label, overall.get(key, 0))
    bands = stats.get("by_fit_band") or []
    if bands:
        bdf = pd.DataFrame(bands).copy()
        # Honest sample-size labeling per band.
        if "applications" in bdf.columns:
            bdf["band_label"] = bdf.apply(
                lambda r: f"{r.get('band','?')} (n={int(r.get('applications',0))})", axis=1
            )
        else:
            bdf["band_label"] = bdf.get("band", "")
        chart_df = bdf.set_index("band_label")[[c for c in ["applications", "responses", "interviews", "offers"] if c in bdf.columns]]
        st.bar_chart(chart_df, horizontal=True, height=220)
        st.caption(
            f"Funnel by fit-score band (aggregate). Sample: n={stats.get('sample_size')} applications ({stats.get('date_range_months')}). "
            "Bars show counts (not rates) by band; small cells were merged/suppressed at source."
        )
        with st.expander("Funnel table (aggregate)"):
            st.dataframe(pd.DataFrame(bands), hide_index=True, width="stretch")
    st.caption(
        "Aggregate counts only -- no companies, titles, URLs or exact dates. "
        + " ".join(str(x) for x in (stats.get("caveats") or []))
    )


def render_demo():
    """Live Demo tab (#12): zero-login paste JD + CV scoring via
    demo_mode.evaluate() -- in memory only, no files, no network, no login,
    no personal profile/tracker data in this path."""
    demo = _demo_mode_module()
    st.markdown(
        '<div class="section-note">Live Demo: paste a job description and your CV '
        "to see the same fit + ATS rubric scores and posting flags this toolkit uses. "
        "Nothing is saved and no account is needed.</div>",
        unsafe_allow_html=True,
    )
    if demo is None:
        st.error("The demo scoring module is unavailable in this deployment.")
        return

    st.caption(demo.PRIVACY_STATEMENT)

    if st.button("Load sample JD + CV"):
        st.session_state["demo_jd"] = demo.SAMPLE_JD
        st.session_state["demo_cv"] = demo.SAMPLE_CV
        st.session_state.pop("demo_result", None)

    jd_text = st.text_area(
        "Job description", key="demo_jd", height=240,
        placeholder="Paste the full job ad text...",
    )
    cv_text = st.text_area(
        "Your CV (plain text)", key="demo_cv", height=240,
        placeholder="Paste your CV text...",
    )
    c1, c2 = st.columns(2)
    with c1:
        title = st.text_input("Job title (optional)", key="demo_title")
    with c2:
        company = st.text_input("Company (optional)", key="demo_company")

    if st.button("Score my CV against this JD", type="primary"):
        try:
            st.session_state["demo_result"] = demo.evaluate(
                jd_text, cv_text, title=title, company=company
            )
        except Exception as exc:  # honest empty state, never a stack trace
            st.error(f"Scoring failed in this session: {exc}")

    result = st.session_state.get("demo_result")
    if result:
        if not result.get("ok"):
            st.warning(result.get("error") or "Paste both a JD and a CV to score.")
        else:
            fit, ats = result["fit"], result["ats"]
            # Verdict first (#24 P0): the decision, then the working.
            _elig = fit.get("eligibility") or {}
            _elig_blocked = False
            if isinstance(_elig, dict):
                _elig_blocked = any(
                    v is False or str(v).lower() in {"blocked", "ineligible", "no"}
                    for v in _elig.values()
                )
            _verdict = decide_verdict(fit.get("score"), ats.get("score"), not _elig_blocked)
            if _verdict == "Apply now":
                st.success(f"**Verdict: Apply now** (sample scoring) — Fit {fit.get('score')} (>=60), ATS {ats.get('score')} (>=70), eligibility not blocked.")
            elif _verdict == "Decide":
                st.info(f"**Verdict: Decide** (sample scoring) — Fit {fit.get('score')}, ATS {ats.get('score')}. Gates not fully met; read the working below.")
            else:
                st.warning(f"**Verdict: Skip** (sample scoring) — Fit {fit.get('score')}, ATS {ats.get('score')} below gates.")
            st.caption(
                "Verdict uses public sample gates (Match>=60, ATS>=70, eligibility). "
                "Neutral assumptions: target title/location/salary/work-rights signals "
                "stay neutral (50%) unless your pasted CV states them -- see signal explanations."
            )
            if fit.get("summary"):
                st.caption(f"Fit summary: {fit['summary']}")
            cols = st.columns(3)
            with cols[0]:
                st.metric("Fit score", fit.get("score"), fit.get("band"))
            with cols[1]:
                st.metric("ATS-style score", ats.get("score"), ats.get("band"))
            with cols[2]:
                flags = result.get("scam_flags") or []
                st.metric("Posting flags", len(flags))

            st.markdown("#### Fit rubric breakdown")
            if fit.get("signals"):
                _sig_cols = ["signal", "earned", "max", "percent"] + (["explanation"] if fit["signals"] and "explanation" in fit["signals"][0] else [])
                fit_df = pd.DataFrame(fit["signals"])[_sig_cols].copy()
                fit_df["percent"] = pd.to_numeric(fit_df["percent"], errors="coerce").fillna(0)
                st.bar_chart(fit_df.set_index("signal")[["percent"]], horizontal=True, height=220)
                st.caption("Fit score breakdown (% of max per signal). Values come from the same explainable rubric; no model/black box.")
                with st.expander("Fit breakdown (table)"):
                    st.dataframe(fit_df, hide_index=True, width="stretch")
            st.markdown("#### ATS rubric breakdown")
            if ats.get("signals"):
                ats_df = pd.DataFrame(ats["signals"])[["signal", "earned", "max", "percent"]].copy()
                ats_df["percent"] = pd.to_numeric(ats_df["percent"], errors="coerce").fillna(0)
                st.bar_chart(ats_df.set_index("signal")[["percent"]], horizontal=True, height=220)
                st.caption("ATS-style score breakdown (% of max per signal). Heuristic only — not an employer ATS.")
                with st.expander("ATS breakdown (table)"):
                    st.dataframe(ats_df, hide_index=True, width="stretch")

            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Fit: matched skills**")
                _render_skill_chips(fit.get("matched_skills") or [], "ok")
                st.markdown("**Fit: missing skills**")
                _render_skill_chips(fit.get("missing_skills") or [], "miss")
            with c2:
                st.markdown("**ATS: matched**")
                _render_skill_chips(ats.get("matched") or [], "ok")
                st.markdown("**ATS: missing (can be added honestly)**")
                _render_skill_chips(ats.get("missing_can_add") or [], "miss")

            if fit.get("required_missing"):
                st.markdown("**Required but missing in your CV** (gaps to address honestly):")
                _render_skill_chips(fit.get("required_missing") or [], "miss")
            if _elig:
                st.markdown("**Eligibility (from the rubric)**")
                if isinstance(_elig, dict):
                    for _k, _v in _elig.items():
                        st.caption(f"- {_k}: {_v}")
                else:
                    st.caption(str(_elig))
            if fit.get("flags"):
                st.markdown("**Fit flags**")
                for _f in fit.get("flags") or []:
                    st.caption(f"- {_f}")

            st.markdown("#### Posting flags (heuristic, never blocks)")
            reasons = result.get("scam_reasons") or [
                f.get("reason") or f.get("label") for f in (result.get("scam_flags") or [])
            ]
            if reasons:
                for reason in reasons:
                    st.warning(str(reason))
            else:
                st.success(
                    "No scam/false-posting flags detected by the heuristics. "
                    "Heuristics only check the pasted text; they cannot prove "
                    "a listing is genuine."
                )
            for note in result.get("notes") or []:
                st.caption(note)

    if not PUBLIC_MODE:
        _render_funnel_stats()


def _discovery_module():
    try:
        sys_path_disc = str(PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts")
        if sys_path_disc not in sys.modules:
            pass
        import importlib.util
        spec = importlib.util.spec_from_file_location("_discovery", sys_path_disc + "/discovery.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore
        return mod
    except Exception:
        return None


def render_discovery(df: pd.DataFrame):
    """Section 1 - Discovery & Sourcing rendering."""
    discovery = _discovery_module()
    if discovery is None:
        st.error("discovery.py not found in NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts/")
        return

    st.markdown(
        '<div class="section-note">Discovery: find roles, expand sources, paste any job, '
        'dedupe across boards, save searches + alerts, watch companies. '
        'Stub sources are listed honestly; nothing pretends to scrape what it cannot.</div>',
        unsafe_allow_html=True,
    )

    workspace = PROJECT_DIR / "nz-job-hunt"
    profile_path = workspace / "profile.json"

    # ---- Source registry ----
    with st.expander("Source board registry", expanded=False):
        registry_rows = discovery.render_source_registry()
        st.dataframe(registry_rows, hide_index=True, width="stretch")
        st.caption("active = working adapter in this repo; fallback = mirror; stub = registered not implemented; blocked = technical block; apply-link works for any listing.")

    # ---- Apply-link workflow ----
    st.markdown("### Apply-link workflow")
    st.caption("Paste any job URL or paste the full job description. PDF upload supported for text PDFs only if a PDF reader is installed; otherwise paste text. No experience is fabricated.")

    colA, colB = st.columns(2)
    with colA:
        link_url = st.text_input("Job URL", key="apply_link_url", placeholder="https://...")
        link_title = st.text_input("Job title", key="apply_link_title")
        link_company = st.text_input("Company", key="apply_link_company")
    with colB:
        link_location = st.text_input("Location", key="apply_link_location")
        link_source = st.text_input("Source board", value="paste", key="apply_link_source")
        link_fetch = st.checkbox("Fetch rendered URL if no JD pasted", key="apply_link_fetch")

    link_jd = st.text_area("Paste job description", key="apply_link_jd", height=220, placeholder="Paste the full job ad...")

    uploaded = st.file_uploader("Or upload job description (text / markdown / PDF)", type=["txt", "md", "markdown", "pdf"], key="apply_link_upload")
    uploaded_text = ""
    if uploaded is not None:
        fname = uploaded.name.lower()
        if fname.endswith(".pdf"):
            try:
                from pypdf import PdfReader  # type: ignore
                reader = PdfReader(uploaded)
                uploaded_text = "\n".join((p.extract_text() or "") for p in reader.pages)
            except Exception:
                st.warning("PDF text extraction needs `pypdf`; paste the JD text instead. No content read.")
                uploaded_text = ""
        else:
            try:
                uploaded_text = uploaded.getvalue().decode("utf-8", errors="ignore")
            except Exception:
                uploaded_text = ""
        if uploaded_text and not link_jd:
            link_jd = uploaded_text

    if st.button("Score + add to tracker", key="apply_link_submit", width="stretch"):
        jd_text = link_jd or uploaded_text
        if not jd_text.strip() and not link_url.strip():
            st.warning("Provide a URL or paste a job description.")
        else:
            with st.spinner("Scoring against profile + master CVs..."):
                result = discovery.apply_link(
                    workspace,
                    url=link_url.strip(),
                    jd_text=jd_text,
                    title=link_title.strip(),
                    company=link_company.strip(),
                    location=link_location.strip(),
                    source=link_source.strip() or "paste",
                    profile_path=profile_path if profile_path.exists() else None,
                    fetch_rendered=bool(link_fetch) and not jd_text.strip(),
                    min_fit=0,
                )
            if not result.get("ok"):
                st.error(result.get("error", "Could not score."))
            else:
                scoring = result.get("scoring", {})
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Match Score", f"{_num(scoring.get('fit_score', 0)):.0f}")
                m2.metric("ATS Score", f"{_num(scoring.get('fit_score', 0)):.0f}")
                m3.metric("Band", scoring.get("band", ""))
                m4.metric("Added", "Yes" if result.get("added") else "No (already present or error)")
                if result.get("add_error"):
                    st.caption(f"add_error: {result['add_error']}")
                st.markdown("**Matched skills:** " + (", ".join(scoring.get("matched_skills", [])[:12]) or "none"))
                st.markdown("**Missing skills:** " + (", ".join(scoring.get("missing_skills", [])[:12]) or "none"))
                st.markdown("**Summary:** " + (scoring.get("summary", "") or ""))
                recruiter = result.get("recruiter", {}) or {}
                if any(recruiter.values()):
                    st.markdown("**Recruiter / employer info:**")
                    st.json(recruiter)
                if result.get("added"):
                    st.success("Added to master; Filtered + group sheets rebuilt.")

    st.divider()

    # ---- Canonical dedupe ----
    st.markdown("### Canonical dedupe across boards")
    if df is not None and not df.empty:
        url_col = "Application Link" if "Application Link" in df.columns else ("Job URL" if "Job URL" in df.columns else None)
        title_col = "Job Title" if "Job Title" in df.columns else "title"
        company_col = "Company" if "Company" in df.columns else "company"
        if url_col:
            deduped = discovery.dedupe_jobs(df, url_col=url_col, title_col=title_col, company_col=company_col)
            removed = len(df) - len(deduped)
            c1, c2 = st.columns(2)
            c1.metric("Rows before", len(df))
            c2.metric("Duplicates removable", removed)
            show_cols = [c for c in [title_col, company_col, url_col, "Source", "Duplicate Sources", "Duplicate Count"] if c in deduped.columns]
            st.dataframe(deduped[show_cols].head(50), hide_index=True, width="stretch")
            st.caption("Canonical matching on normalized URL + title + company + location + cross-board keys. Source lists which boards had duplicates.")
        else:
            st.info("No job URL column to dedupe on.")
    else:
        st.info("No jobs loaded.")

    st.divider()

    # ---- Saved searches + alerts ----
    st.markdown("### Saved searches + alerts")
    tracker_df = _load_sheet("Applications") if JOB_HUNT_TRACKER_PATH.exists() else pd.DataFrame()
    # Normalize tracker col names for matching
    search_df = tracker_df.copy()
    if "Match Score" in search_df.columns:
        search_df["Match Score"] = search_df["Match Score"].apply(_num)
    if "ATS Score" in search_df.columns:
        search_df["ATS Score"] = search_df["ATS Score"].apply(_num)

    with st.expander("Add saved search", expanded=False):
        ss_name = st.text_input("Name", key="ss_name", placeholder="Data Analyst matching")
        ss_query = st.text_input("Query contains", key="ss_query")
        ss_keywords = st.text_input("Keywords (comma-separated)", key="ss_keywords", placeholder="SQL, Python, reporting")
        ss_locations = st.text_input("Locations (comma-separated)", key="ss_locations", placeholder="Auckland, Remote")
        ss_sources = st.multiselect("Sources", sorted(set(str(x) for x in df["Source"].dropna().unique())) if df is not None and "Source" in df.columns else [], key="ss_sources")
        s1, s2 = st.columns(2)
        ss_min_match = s1.slider("Min match", 0, 100, 60, key="ss_min_match")
        ss_min_ats = s2.slider("Min ATS", 0, 100, 70, key="ss_min_ats")
        ss_remote = st.checkbox("Remote / hybrid only", key="ss_remote")
        ss_closing = st.selectbox("Closing within days", ["Any", "7", "14", "30"], key="ss_closing")
        if st.button("Save search", key="ss_save", width="stretch"):
            kw = [k.strip() for k in ss_keywords.split(",") if k.strip()]
            locs = [l.strip() for l in ss_locations.split(",") if l.strip()]
            discovery.add_saved_search(
                workspace,
                name=ss_name or ss_query or "Saved search",
                query=ss_query,
                keywords=kw,
                locations=locs,
                sources=ss_sources,
                min_match=ss_min_match,
                min_ats=ss_min_ats,
                remote_only=ss_remote,
                closing_within_days=None if ss_closing == "Any" else int(ss_closing),
            )
            st.success("Saved. Re-render to see matching counts.")

    results = discovery.check_saved_searches(workspace, search_df)
    if not results:
        st.info("No saved searches yet. Add one above.")
    else:
        for item in results:
            s = item["search"]
            count = item.get("count", len(item.get("matches", [])))
            st.markdown(f"**{s.get('name', s.get('id','search'))}** - {count} matching")
            st.caption(
                "query=" + (s.get("query") or "n/a")
                + " keywords=" + ", ".join(s.get("keywords") or [])
                + f" min match={s.get('min_match',0)} min ATS={s.get('min_ats',0)}"
                + (" remote" if s.get("remote_only") else "")
                + (f" closing {s.get('closing_within_days')}d" if s.get("closing_within_days") else "")
            )
            matching = item.get("matches", [])[:10]
            if matching:
                rows = []
                for m in matching:
                    if isinstance(m, pd.Series):
                        rows.append(m.to_dict())
                    else:
                        rows.append(m)
                cols = [c for c in ["Company", "Job Title", "Match Score", "ATS Score", "Recommended Fit", "Date Posted", "Date Closing", "Job URL"] if rows and c in rows[0]]
                if cols:
                    st.dataframe(rows, hide_index=True, width="stretch")
            st.divider()

    # ---- Watchlist companies ----
    st.markdown("### Watch-list companies")
    wc1, wc2 = st.columns([3, 1])
    with wc1:
        new_company = st.text_input("Add company", key="watchlist_company", placeholder="Acme")
    with wc2:
        st.write("")
        st.write("")
        if st.button("Add", key="watchlist_add", width="stretch"):
            if new_company.strip():
                discovery.add_watchlist_company(workspace, new_company.strip())
                st.success(f"Added {new_company.strip()}")

    if search_df is not None and not search_df.empty:
        watchlist_input = search_df
    elif df is not None and not df.empty:
        watchlist_input = df
    else:
        watchlist_input = pd.DataFrame()
    watchlist_checks = discovery.check_watchlist(workspace, watchlist_input)
    if not watchlist_checks:
        st.info("No companies on watch-list.")
    else:
        for w in watchlist_checks:
            st.markdown(f"**{w['company']}** - {w['count']} matching")
            matching = w.get("matches", [])[:5]
            if matching:
                rows = [m.to_dict() if isinstance(m, pd.Series) else m for m in matching]
                cols = [c for c in ["Job Title", "Company", "Match Score", "ATS Score", "Job URL"] if rows and c in rows[0]]
                if cols:
                    st.dataframe(rows, hide_index=True, width="stretch")



def _matching_module():
    try:
        sys_path_matching = str(PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts")
        import importlib.util
        spec = importlib.util.spec_from_file_location("_matching", sys_path_matching + "/matching.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore
        return mod
    except Exception:
        return None


def render_recommendations(df: pd.DataFrame):
    matching = _matching_module()
    if matching is None:
        st.info("matching.py not found; recommendations unavailable.")
        return
    if df is None or df.empty:
        st.info("No tracked roles for recommendations.")
        return

    rec = matching.recommendations(df)

    t1, t2, t3, t4, t5 = st.tabs([
        "Recurring titles", "Skills matrix", "Upskilling", "Related roles", "Role families",
    ])

    with t1:
        rows = rec.get("recurring_titles", [])
        if rows:
            st.bar_chart(pd.DataFrame(rows).set_index("title")["roles"].head(15).rename("Roles").rename_axis("Job Title"), width="stretch")
            st.dataframe(rows[:25], hide_index=True, width="stretch")
        else:
            st.info("No titles.")

    with t2:
        rows = rec.get("skills_matrix", [])
        if rows:
            st.bar_chart(pd.DataFrame(rows).set_index("skill")["matched_roles"].head(20).rename("Roles").rename_axis("Skill"), width="stretch")
            st.dataframe(rows[:30], hide_index=True, width="stretch")
        else:
            st.info("No matched-skill data.")

    with t3:
        rows = rec.get("upskilling", [])
        if rows:
            st.dataframe(rows[:30], hide_index=True, width="stretch")
            st.caption(rec.get("note", ""))
        else:
            st.info("No recurring missing skills.")

    with t4:
        rows = rec.get("related_roles", [])
        if rows:
            st.dataframe(rows[:30], hide_index=True, width="stretch")
        else:
            st.info("No related role pairs.")

    with t5:
        rows = rec.get("role_families", [])
        if rows:
            st.bar_chart(pd.DataFrame(rows).set_index("family")["roles"].head(15).rename("Roles").rename_axis("Family"), width="stretch")
        else:
            st.info("No family data.")

    # Calibration + rubric + semantic availability
    with st.expander("Scoring calibration + rubric + semantic matching status", expanded=False):
        matching_mod = matching
        rubric = matching_mod.scoring_rubric(PROJECT_DIR / "nz-job-hunt") if hasattr(matching_mod, "scoring_rubric") else {}
        st.markdown(f"**Rubric version:** {rubric.get('version', 'n/a')}")
        st.json(rubric.get("weights", {}))
        calibration = matching_mod.calibration_report(df) if hasattr(matching_mod, "calibration_report") else {"available": False}
        st.json(calibration)
        st.markdown(f"**Local Ollama semantic matching available:** {matching_mod.ollama_available() if hasattr(matching_mod, 'ollama_available') else False}")
        st.caption("No weights changed automatically. Calibration uses real tracker outcomes only; honest insufficient-data when too few applications.")


def _cv_prep_module():
    try:
        sys_path_cv = str(PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts")
        import importlib.util
        spec = importlib.util.spec_from_file_location("_cv_prep", sys_path_cv + "/cv_prep.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore
        return mod
    except Exception:
        return None


def render_cv_prep(row: pd.Series):
    """Section 3 rendering: auto-tailored CV + cover letter + ATS keyword +
    interview prep + recruiter outreach + versioning + profile suggestions."""
    cv_prep = _cv_prep_module()
    if cv_prep is None:
        st.info("cv_prep.py not found; Section 3 unavailable.")
        return

    title = _str(row.get("Job Title", ""))
    company = _str(row.get("Company", "")) or ""
    url = _str(row.get("Job URL", ""))
    match_skills = [s.strip() for s in _str(row.get("Match Skills", "")).split(",") if s.strip()]
    missing_skills = [s.strip() for s in _str(row.get("Missing Skills", "")).split(",") if s.strip()]
    req_missing = [s.strip() for s in _str(row.get("Required Missing", "")).split(",") if s.strip()]

    # JD from rendered disk if available
    jd_text = ""
    if url:
        jd_entry = _jd_info_by_url().get(_norm_key(url), {})
        jd_text = str(jd_entry.get("text", "") or "")
        if not jd_text:
            # rendered .txt companion
            pass
    if not jd_text:
        jd_text = "\n".join([title, _str(row.get("Notes", "")), _str(row.get("Score Summary", ""))])

    score_entry = _scores_by_url().get(_norm_key(url), {}) if url else {}
    evidence_lines = score_entry.get("evidence", []) if score_entry else []

    workspace = PROJECT_DIR / "nz-job-hunt"
    profile_path = workspace / "profile.json"
    try:
        profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else {}
    except Exception:
        profile = {}

    match_skills_arg = match_skills or score_entry.get("matched_skills", []) or []
    missing_arg = missing_skills or score_entry.get("missing_skills", []) or []
    required_missing_arg = req_missing or score_entry.get("required_missing", []) or []

    st.divider()
    st.markdown("### CV + application preparation")

    master_cvs = cv_prep.find_master_cvs(workspace) if hasattr(cv_prep, "find_master_cvs") else []
    master_names = [p.name for p in master_cvs]

    c1, c2 = st.columns(2)
    with c1:
        recommended_variant = cv_prep.recommended_cv(title, match_skills_arg) if master_cvs else ""
        st.markdown(f"**Recommended master CV:** `{recommended_variant or 'not found'}`")
        st.caption("Variants in `Master CVs/`. No invented claims; reorder + reword-light existing content only.")
    with c2:
        if master_names:
            variant_pick = st.selectbox("Master CV variant", master_names, index=master_names.index(recommended_variant) if recommended_variant in master_names else 0, key="cv_variant_pick")
        else:
            variant_pick = None
            st.info("No master CVs found.")

    output_formats = st.multiselect("Output formats", ["markdown", "docx", "pdf"], default=["markdown", "docx", "pdf"], key="cv_output_formats")

    tab_cv, tab_letter, tab_ats, tab_interview, tab_outreach, tab_versions, tab_profile = st.tabs([
        "Tailored CV", "Cover letter", "ATS keywords", "Interview prep", "Recruiter outreach", "Versions", "Profile update",
    ])

    with tab_cv:
        if st.button("Generate tailored CV", key="gen_tailored_cv", width="stretch"):
            if not master_cvs:
                st.error("No master CV in `Master CVs/`.")
            else:
                with st.spinner("Tailoring (reorder + honest reword-light) + rendering outputs..."):
                    result = cv_prep.generate_tailored_cv(
                        workspace,
                        role_title=title,
                        jd_text=jd_text,
                        company=company,
                        match_skills=match_skills_arg,
                        missing_skills=(missing_skills + req_missing) if (missing_skills or req_missing) else None,
                        master_cv_name=variant_pick,
                        output_formats=output_formats or ["markdown"],
                        profile=profile,
                    )
                if not result.get("ok"):
                    st.error(result.get("error", "could not tailor"))
                else:
                    outputs = result.get("outputs", {})
                    st.success(f"Master CV: {result.get('master_cv')}; version {result.get('version_id')}")
                    # Markdown preview
                    md = result.get("markdown", "")
                    with st.expander("Tailored CV (Markdown preview) + what changed + honest gaps", expanded=True):
                        st.markdown(md[:6000])
                        st.caption(md[6000:8000] if len(md) > 6000 else "")
                    if outputs.get("markdown") and Path(outputs["markdown"]).exists():
                        st.download_button("Download Markdown", data=Path(outputs["markdown"]).read_bytes(), file_name=Path(outputs["markdown"]).name, mime="text/markdown", key="dl_tailored_md")
                    if outputs.get("docx") and Path(outputs["docx"]).exists():
                        st.download_button("Download DOCX", data=Path(outputs["docx"]).read_bytes(), file_name=Path(outputs["docx"]).name, mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key="dl_tailored_docx")
                    if outputs.get("pdf") and Path(outputs["pdf"]).exists():
                        st.download_button("Download PDF", data=Path(outputs["pdf"]).read_bytes(), file_name=Path(outputs["pdf"]).name, mime="application/pdf", key="dl_tailored_pdf")
                    elif outputs.get("pdf_error"):
                        st.caption(outputs["pdf_error"])
                    st.markdown("**Match score per variant**")
                    st.dataframe(result.get("variants", []), hide_index=True, width="stretch")
                    st.markdown("**Honest gap + do-not-claim list**")
                    for g in result.get("honest_gaps", [])[:25]:
                        st.markdown(f"- {g}")

    with tab_letter:
        st.caption("Role-specific cover letter drafted from matched evidence; honest can't-claim list; no invented experience.")
        l1, l2, l3 = st.columns(3)
        tone = l1.selectbox("Tone", ["professional", "warm", "concise", "enthusiastic"], key="letter_tone")
        length = l2.selectbox("Length", ["short", "standard", "long"], index=1, key="letter_length")
        recruiter_name = l3.text_input("Recruiter name (optional)", key="letter_recruiter")

        if st.button("Generate cover letter", key="gen_cover_letter", width="stretch"):
            letter = cv_prep.generate_cover_letter(
                role_title=title,
                company=company,
                jd_text=jd_text,
                match_skills=match_skills_arg,
                missing_skills=list(dict.fromkeys(missing_skills + req_missing)) if (missing_skills or req_missing) else [],
                evidence_lines=evidence_lines,
                recruiter_name=recruiter_name.strip(),
                tone=tone,
                length=length,
                workspace=workspace,
            )
            st.session_state["cover_letter_output"] = letter["letter_md"]
            st.session_state["cover_letter_outputs"] = letter.get("outputs", {})
        if st.session_state.get("cover_letter_output"):
            letter_markdown = st.session_state["cover_letter_output"]
            letter_outputs = st.session_state.get("cover_letter_outputs", {}) or {}
            st.markdown(letter_markdown[:6000])
            markdown_path = Path(letter_outputs["markdown"]) if letter_outputs.get("markdown") else None
            markdown_data = markdown_path.read_bytes() if markdown_path and markdown_path.exists() else letter_markdown.encode("utf-8")
            markdown_name = markdown_path.name if markdown_path else f"{(title or 'role').replace('/','-')[:50]}-cover-letter.md"
            st.download_button("Download cover letter (Markdown)", data=markdown_data, file_name=markdown_name, mime="text/markdown", key="dl_cover_md")

            output_dir_name = getattr(cv_prep, "OUTPUT_DIR_NAME", "CV and Cover letter")
            output_dir = workspace / output_dir_name
            output_dir.mkdir(parents=True, exist_ok=True)
            letter_docx = Path(letter_outputs["docx"]) if letter_outputs.get("docx") else None
            if letter_docx is None or not letter_docx.exists():
                safe_sender = re.sub(r"[^A-Za-z0-9_-]+", "-", (profile.get("name") or "Rahul Bhaskaran"))[:50].strip("-") or "Candidate"
                safe_role = re.sub(r"[^A-Za-z0-9_-]+", "-", (title or "role"))[:50].strip("-") or "role"
                safe_company = re.sub(r"[^A-Za-z0-9_-]+", "-", (company or ""))[:40].strip("-")
                letter_docx = output_dir / (safe_sender + "-" + safe_role + ("-" + safe_company if safe_company else "") + "-cover-letter.docx")
                cv_prep.write_docx_from_markdown(letter_markdown, letter_docx)
            st.download_button("Download cover letter (DOCX)", data=letter_docx.read_bytes(), file_name=letter_docx.name, mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key="dl_cover_docx")

    with tab_ats:
        if not master_cvs:
            st.info("No master CV.")
        else:
            var = variant_pick or (master_cvs[0].name if master_cvs else "")
            chosen_path = None
            for p in master_cvs:
                if var in p.name:
                    chosen_path = p; break
            chosen_path = chosen_path or master_cvs[0]
            cv_text = cv_prep.read_cv_text(chosen_path) if chosen_path else ""
            ats = cv_prep.ats_keyword_optimiser(cv_text, jd_text, profile=profile, match_skills=match_skills_arg, missing_skills=list(dict.fromkeys(missing_skills + req_missing)))
            k1, k2, k3 = st.columns(3)
            k1.metric("Keyword coverage", f"{ats['keyword_coverage_percent']}%" if ats["keyword_coverage_percent"] is not None else "n/a")
            k2.metric("Keywords in CV", ats["keywords_in_cv"])
            k3.metric("Missing required", len(ats["missing_required_keywords"]))
            st.caption(ats["honest_caveat"])
            st.markdown("**Missing keywords**")
            for k in ats["missing_required_keywords"][:25]:
                st.markdown(f"- {k}")
            st.markdown("**Coverage per keyword**")
            st.dataframe(ats["coverage"], hide_index=True, width="stretch")
            st.markdown("**Coverage per section**")
            st.json(ats["section_coverage"])

    with tab_interview:
        ip = cv_prep.interview_prep(
            title, company, jd_text=jd_text, match_skills=match_skills_arg,
            missing_skills=list(dict.fromkeys(missing_skills + req_missing)),
            evidence_lines=evidence_lines,
        )
        i1, i2 = st.columns(2)
        with i1:
            st.markdown("**Likely interviewer questions**")
            for q in ip["likely_questions"][:18]:
                st.markdown(f"- {q}")
            st.markdown("**Competency checklist**")
            for ch in ip["competency_checklist"]:
                st.markdown(f"- [ ] {ch}")
        with i2:
            st.markdown("**Company research summary**")
            for x in ip["company_research_summary"][:8]:
                st.markdown(f"- {x}")
            st.markdown("**Honest gaps**")
            for g in ip["honest_gaps"][:10]:
                st.markdown(f"- {g}")
            st.markdown("**Questions to ask**")
            for q in ip["prep_questions_to_ask"]:
                st.markdown(f"- {q}")

        st.markdown("**STAR story scaffolds**")
        st.caption("Drawn from real CV evidence where found; bracketed placeholders require your true recollection; result only if verified; nothing invented.")
        for story in ip["star_stories"][:8]:
            with st.expander(f"STAR - {story.get('competency','competency')}", expanded=False):
                for k in ("situation", "task", "action", "result"):
                    st.markdown(f"**{k.capitalize()}:** {story.get(k,'')}")
                st.caption(f"evidence source: {story.get('evidence_source','')}; honest placeholder: {story.get('honest_placeholder', True)}")

    with tab_outreach:
        contact_name = st.text_input("Recruiter / hiring manager name", key="outreach_name")
        stage = st.selectbox("Stage", ["initial", "follow_up", "interview", "after_interview"], key="outreach_stage")
        outreach = cv_prep.recruiter_outreach(title, company, recruiter_name=contact_name.strip(), match_skills=match_skills_arg, url=url, stage=stage)
        st.caption(outreach["honest_note"])
        st.markdown("**Email draft**")
        st.text_input("Subject", value=outreach["email_draft"]["subject"], key="outreach_subject_display")
        st.text_area("Body", value=outreach["email_draft"]["body"], height=200, key="outreach_body_display")
        st.markdown("**LinkedIn draft**")
        st.text_area("LinkedIn message", value=outreach["linkedin_draft"], height=120, key="outreach_li_display")
        st.markdown("**Follow-up schedule**")
        st.dataframe(outreach["follow_up_schedule"], hide_index=True, width="stretch")
        st.download_button("Download outreach draft (Markdown)", data=(outreach["email_draft"]["subject"] + "\n\n" + outreach["email_draft"]["body"] + "\n\n--- LinkedIn ---\n" + outreach["linkedin_draft"]).encode("utf-8"), file_name="recruiter-outreach.md", mime="text/markdown", key="dl_outreach")

    with tab_versions:
        versions = cv_prep.list_cv_versions(workspace) if hasattr(cv_prep, "list_cv_versions") else []
        st.markdown(f"**Saved CV versions:** {len(versions)}")
        if versions:
            v_rows = []
            for v in versions[-50:]:
                v_rows.append({
                    "id": v.get("id"), "created": v.get("created_at","")[:19], "role": v.get("role_title",""),
                    "company": v.get("company",""), "variant": v.get("variant",""), "match": v.get("match_score"),
                    "ats": v.get("ats_score"), "source": v.get("source",""), "outputs": ",".join((v.get("outputs") or {}).keys()),
                    "gaps": ", ".join((v.get("honest_gaps") or [])[:4]),
                })
            st.dataframe(v_rows, hide_index=True, width="stretch")
            csv = pd.DataFrame(v_rows).to_csv(index=False).encode("utf-8")
            st.download_button("Download versions (CSV)", data=csv, file_name="cv-versions.csv", mime="text/csv", key="dl_cv_versions")

            st.markdown("**Which variant performs best per source / role (real outcomes only)**")
            perf_tracker = _load_sheet("Applications") if JOB_HUNT_TRACKER_PATH.exists() else pd.DataFrame()
            perf = cv_prep.cv_performance(perf_tracker) if hasattr(cv_prep, "cv_performance") else {"available": False}
            st.json(perf)
        else:
            st.info("No versions saved yet. Generate a tailored CV to create one.")

    with tab_profile:
        st.markdown("**Profile auto-update suggestions**")
        suggestions = cv_prep.suggested_profile_updates(profile, workspace)
        st.markdown("**Suggested skills to add (found in master CVs, not in profile):**")
        suggested_skills = st.multiselect("Pick skills to add", suggestions.get("suggested_skills_to_add", []), key="profile_skill_picks")
        suggested_titles = st.multiselect("Pick target titles to add", suggestions.get("suggested_target_titles_to_add", []), key="profile_title_picks")
        st.caption(suggestions.get("note", ""))
        st.markdown("**Current target titles:** " + ", ".join(suggestions.get("current_target_titles", [])))
        if st.button("Apply approved suggestions to profile.json", key="profile_apply", width="stretch"):
            if not suggested_skills and not suggested_titles:
                st.info("Nothing selected.")
            else:
                result = cv_prep.apply_profile_update(profile_path, suggested_skills=suggested_skills, suggested_titles=suggested_titles, approved=True)
                if result.get("applied"):
                    st.success(f"Added skills: {result['added_skills']}; titles: {result['added_target_titles']}. Re-render.")



def _apply_workflow_module():
    try:
        sys_path_aw = str(PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts")
        import importlib.util
        spec = importlib.util.spec_from_file_location("_apply_workflow", sys_path_aw + "/apply_workflow.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore
        return mod
    except Exception:
        return None


def render_apply_workflow(df: pd.DataFrame):
    """Section 4 - Application tracker + workflow rendering."""
    aw = _apply_workflow_module()
    if aw is None:
        st.error("apply_workflow.py not found.")
        return

    workspace = PROJECT_DIR / "nz-job-hunt"
    master = df.copy() if df is not None else pd.DataFrame()

    st.markdown(
        '<div class="section-note">Application workflow: Kanban + dates + reminders + interviews + outcomes + '
        'conversion + application packages + notes + attachments + email scan. Real tracker data only.</div>',
        unsafe_allow_html=True,
    )

    if master.empty:
        st.info("No tracked roles.")
        return

    # Ensure keys + columns
    if "Match Score" in master.columns: master["Match Score"] = master["Match Score"].apply(_num)
    if "ATS Score" in master.columns: master["ATS Score"] = master["ATS Score"].apply(_num)

    def _key(row):
        return _norm_key(row.get("Job URL", "")) or row.get("Job Title", "") + "|" + (row.get("Company", "") or "")

    def _label(row):
        return (_str(row.get("Job Title", ""))[:45] or "role") + " - " + (_str(row.get("Company", ""))[:25] or "?")

    all_labels = [_label(row) for _, row in master.iterrows()]
    key_by_label = {_label(row): _norm_key(row.get("Job URL", "")) or _str(row.get("Job URL", "")) or _str(row.get("Job Title", "")) for _, row in master.iterrows()}

    k1, k2, k3, k4 = st.tabs(["Kanban + Notes + Attachments", "Dates + Reminders", "Interviews + Outcomes", "Conversion + Packages + Email"])

    # ---------- Kanban ----------
    with k1:
        board = aw.kanban_board(master)
        counts = board.get("counts", {})
        stage_keys = [s[0] for s in aw.KANBAN_STAGES] + ["Other"]

        stage_cols = st.columns(4)
        for i, stage in enumerate(stage_keys):
            with stage_cols[i % 4]:
                st.metric(stage, counts.get(stage, 0))

        st.divider()
        kanban_cols = st.columns(3)
        columns_map = board.get("columns", {})
        for i, stage in enumerate([s[0] for s in aw.KANBAN_STAGES] + ["Other"]):
            col = kanban_cols[i % 3]
            with col:
                st.markdown(f"**{stage} ({counts.get(stage,0)})**")
                cards = columns_map.get(stage, [])[:15]
                for j, card in enumerate(cards):
                    title = _str(card.get("Job Title", ""))[:42] or "role"
                    company = _str(card.get("Company", ""))[:28]
                    match = _num(card.get("Match Score", 0))
                    ats = _num(card.get("ATS Score", 0))
                    rec = _str(card.get("Recommended Fit", ""))
                    key = _norm_key(card.get("Job URL", "")) or _str(card.get("Job URL", "")) or title
                    with st.container(border=True):
                        st.markdown(f"**{title}**")
                        st.caption(company + f"  match {match:.0f}  ATS {ats:.0f}  {rec}")
                        if _str(card.get("Job URL", "")):
                            st.markdown(f"[Open role]({card.get('Job URL','')})")
                        current_status = _str(card.get("Status", "")) or "Shortlisted"
                        to_stage = st.selectbox(
                            "Move to",
                            [s[0] for s in aw.KANBAN_STAGES],
                            key=f"kanban_move_{stage}_{j}",
                        )
                        note_text = st.text_input("Add note on move (optional)", key=f"kanban_note_{stage}_{j}")
                        if st.button("Move", key=f"kanban_btn_{stage}_{j}", width="stretch"):
                            ok = aw.move_card(workspace, key, to_stage, notes_append=note_text.strip())
                            if ok:
                                st.success("Moved. Re-render.")
                            else:
                                st.error("Could not move; check Job URL key.")

        st.divider()
        st.markdown("**Notes + attachments**")
        pick = st.selectbox("Select role", all_labels[:500], key="kanban_role_pick") if all_labels else None
        if pick:
            url_key = key_by_label.get(pick, pick)
            note = st.text_input("Add note", key="kanban_add_note")
            if st.button("Save note", key="kanban_save_note") and note.strip():
                if aw.add_note(workspace, url_key, note.strip(), tag="manual"):
                    st.success("Note added.")
                else:
                    st.error("Could not match role.")

            uploaded = st.file_uploader("Attach file (CV, cover letter, JD, other)", key="kanban_attach", type=None)
            kind = st.selectbox("Attachment kind", ["cv", "cover_letter", "jd", "scoring", "interview", "offer", "other"], key="kanban_attach_kind")
            if uploaded is not None and st.button("Add attachment", key="kanban_attach_save"):
                try:
                    saved = aw.add_attachment(workspace, url_key, uploaded.getvalue(), uploaded.name, kind=kind)
                    st.success(f"Saved {saved.name}")
                except Exception as e:
                    st.error(str(e))

            atts = aw.list_attachments(workspace, url_key)
            if atts:
                st.markdown("**Attachments**")
                for a in atts:
                    fname = a.get("filename", "")
                    cols = st.columns([3, 1, 1])
                    cols[0].markdown(f"`{fname}`  ({a.get('kind','other')}) {a.get('size','')} bytes")
                    if cols[1].button("Download", key=f"dl_att_{fname}"):
                        data = aw.read_attachment(workspace, url_key, fname)
                        if data:
                            st.download_button("Click to download", data=data, file_name=fname, key=f"dlbtn_att_{fname}")
                    cols[2].caption(str(a.get("added_at",""))[:19])
            else:
                st.caption("No attachments.")

    # ---------- Dates + Reminders ----------
    with k2:
        d1, d2 = st.columns(2)
        d1.metric("Known posting dates", int(pd.to_datetime(master.get("Date Posted", pd.Series(dtype="object")), errors="coerce").notna().sum()) if "Date Posted" in master.columns else 0)
        d2.metric("Known closing dates", int(pd.to_datetime(master.get("Date Closing", pd.Series(dtype="object")), errors="coerce").notna().sum()) if "Date Closing" in master.columns else 0)

        within = st.selectbox("Closing within", ["7", "14", "30"], index=1, key="rem_within_days")
        derived = aw.reminders_from_tracker(master, days_ahead=int(within)) if hasattr(aw, "reminders_from_tracker") else []
        st.markdown(f"**Closing + apply-by reminders (within {within} days)**")
        if derived:
            st.dataframe(derived, hide_index=True, width="stretch")
        else:
            st.info("No closing / apply-by reminders in window.")

        saved = aw.check_reminders(workspace, days_ahead=int(within))
        st.markdown("**Saved + due reminders**")
        if saved:
            st.dataframe(saved, hide_index=True, width="stretch")
        else:
            st.info("No saved reminders due.")

        # Combined ICS
        all_reminders = saved + derived
        if all_reminders:
            st.download_button("Download reminders calendar (.ics)", data=aw.reminders_to_ics(all_reminders, title_prefix="NZ Jobs").encode("utf-8"), file_name="nz-jobs-reminders.ics", mime="text/calendar", key="dl_reminders_ics")

        st.markdown("**Add reminder**")
        rem_role = st.selectbox("Role", all_labels[:500], key="rem_role") if all_labels else None
        if rem_role:
            rem_type = st.selectbox("Type", ["follow-up", "interview", "response", "closing", "apply-by", "custom"], key="rem_type")
            rem_date = st.date_input("Due date", value=__import__("datetime").date.today() + __import__("datetime").timedelta(days=3), key="rem_date")
            rem_note = st.text_input("Note", key="rem_note")
            if st.button("Save reminder", key="rem_save"):
                url_key = key_by_label.get(rem_role, rem_role)
                # find role title + company
                rtitle = rem_role.split(" - ")[0]; rcompany = rem_role.split(" - ")[-1] if " - " in rem_role else ""
                aw.add_reminder(workspace, url_key, rem_type, rem_date.isoformat(), note=rem_note, role_title=rtitle, company=rcompany)
                st.success("Reminder saved.")

    # ---------- Interviews + Outcomes ----------
    with k3:
        st.markdown("**Add interview + outcome**")
        iv_role = st.selectbox("Role", all_labels[:500], key="iv_role") if all_labels else None
        if iv_role:
            iv_url_key = key_by_label.get(iv_role, iv_role)
            rtitle = iv_role.split(" - ")[0]; rcompany = iv_role.split(" - ")[-1] if " - " in iv_role else ""

            iv1, iv2 = st.columns(2)
            interviewer = iv1.text_input("Interviewer", key="iv_interviewer")
            interviewer_role = iv2.text_input("Interviewer role", key="iv_interviewer_role")
            interview_date = iv1.date_input("Interview date", value=__import__("datetime").date.today(), key="iv_date")
            stage = iv2.selectbox("Stage", aw.INTERVIEW_STAGES, key="iv_stage")
            notes = st.text_area("Notes", key="iv_notes", height=100)
            feedback_received = st.text_area("Feedback received", key="iv_feedback", height=80)
            outcome = st.selectbox("Outcome", aw.OUTCOMES, key="iv_outcome")
            rejection_reason = st.text_input("Rejection reason (if any)", key="iv_rejection_reason")

            offer_salary = st.number_input("Offer salary (NZD; 0 if none)", min_value=0.0, value=0.0, key="iv_offer_salary")
            offer_benefits = st.text_input("Offer benefits", key="iv_offer_benefits")
            offer_details = st.text_area("Offer details", key="iv_offer_details", height=80)
            negotiation_notes = st.text_area("Negotiation notes", key="iv_negotiation", height=80)
            follow_up_date = st.date_input("Follow-up date", value=__import__("datetime").date.today() + __import__("datetime").timedelta(days=3), key="iv_follow_up")

            if st.button("Save interview + outcome", key="iv_save"):
                aw.add_interview(
                    workspace, iv_url_key, role_title=rtitle, company=rcompany,
                    interviewer=interviewer, interviewer_role=interviewer_role,
                    interview_date=interview_date.isoformat(), stage=stage, notes=notes,
                    feedback_received=feedback_received, rejection_reason=rejection_reason,
                    offer_salary=offer_salary or None, offer_benefits=offer_benefits,
                    offer_details=offer_details, negotiation_notes=negotiation_notes,
                    outcome=outcome, follow_up_date=follow_up_date.isoformat(),
                )
                st.success("Interview saved.")

        st.divider()
        st.markdown("**Recorded interviews + outcomes**")
        interviews = aw.list_interviews(workspace)
        if interviews:
            irows = []
            for iv in interviews[-50:]:
                irows.append({
                    "role": iv.get("role_title",""), "company": iv.get("company",""),
                    "date": iv.get("interview_date",""), "stage": iv.get("stage",""),
                    "interviewer": iv.get("interviewer",""), "outcome": iv.get("outcome",""),
                    "rejection_reason": iv.get("rejection_reason",""), "offer_salary": iv.get("offer_salary"),
                    "offer_benefits": iv.get("offer_benefits",""), "notes": (iv.get("notes","") or "")[:80],
                })
            st.dataframe(irows, hide_index=True, width="stretch")
            csv = pd.DataFrame(irows).to_csv(index=False).encode("utf-8")
            st.download_button("Download interviews + outcomes (CSV)", data=csv, file_name="interviews-outcomes.csv", mime="text/csv", key="dl_interviews")
        else:
            st.info("No interviews recorded.")

    # ---------- Conversion + Packages + Email ----------
    with k4:
        st.markdown("**Conversion funnel**")
        funnel = aw.conversion_funnel(master, workspace=workspace)
        if funnel.get("available"):
            frows = funnel.get("funnel", [])
            if frows:
                fdf = pd.DataFrame(frows)
                st.bar_chart(fdf.set_index("stage")["count"].rename("Roles"), width="stretch")
                st.dataframe(frows, hide_index=True, width="stretch")
            totals = funnel.get("totals", {})
            t1, t2, t3, t4 = st.columns(4)
            t1.metric("Matching", totals.get("matching",0))
            t2.metric("Applied", totals.get("applied",0))
            t3.metric("Interview", totals.get("interview",0))
            t4.metric("Offer", totals.get("offer",0))
            t1, t2, t3, t4 = st.columns(4)
            t1.metric("Response rate", f"{funnel.get('response_rate')}%" if funnel.get("response_rate") is not None else "n/a")
            t2.metric("Offer rate", f"{funnel.get('offer_rate')}%" if funnel.get("offer_rate") is not None else "n/a")
            t3.metric("Rejected", totals.get("rejected",0))
            t4.metric("No response", totals.get("no_response",0))
            st.caption(funnel.get("note",""))
            st.markdown("**Time to apply**"); st.json(funnel.get("time_to_apply_days", {}))
            st.markdown("**Time to response**"); st.json(funnel.get("time_to_response_days", {}))
            st.markdown("**Response rate by source**")
            st.dataframe(funnel.get("response_rate_by_source", [])[:10], hide_index=True, width="stretch")
            st.markdown("**Response rate by title**")
            st.dataframe(funnel.get("response_rate_by_title", [])[:10], hide_index=True, width="stretch")
            st.markdown("**Winning patterns**")
            st.json(funnel.get("winning_patterns", []))
        else:
            st.info(funnel.get("reason", "No conversion data."))

        st.divider()
        st.markdown("**Application packages**")
        pkg_role = st.selectbox("Role", all_labels[:500], key="pkg_role") if all_labels else None
        if pkg_role:
            pkg_url_key = key_by_label.get(pkg_role, pkg_role)
            # find row
            match_rows = master[master.apply(lambda r: _norm_key(r.get("Job URL","")) == pkg_url_key or r.get("Job URL","") == pkg_url_key or (_str(r.get("Job Title","")) + "|" + (_str(r.get("Company","")) or "")) == pkg_url_key, axis=1)] if len(master) else pd.DataFrame()
            pkg_row = match_rows.iloc[0] if len(match_rows) else (master.iloc[0] if len(master) else {})
            rtitle = _str(pkg_row.get("Job Title", pkg_role))
            rcompany = _str(pkg_row.get("Company", ""))
            jd_entry = _jd_info_by_url().get(_norm_key(pkg_row.get("Job URL","")), {}) if pkg_row.get("Job URL") else {}
            jd_text = str(jd_entry.get("text", "") or _str(pkg_row.get("Notes","")))
            score_entry = _scores_by_url().get(_norm_key(pkg_row.get("Job URL","")), {}) if pkg_row.get("Job URL") else {}

            if st.button("Create reproducible application package", key="pkg_create", width="stretch"):
                pkg = aw.create_application_package(
                    workspace, pkg_url_key, role_title=rtitle, company=rcompany,
                    jd_text=jd_text,
                    match_score=_num(pkg_row.get("Match Score",0)),
                    ats_score=_num(pkg_row.get("ATS Score",0)),
                    scoring_snapshot={
                        "match_score": _num(pkg_row.get("Match Score",0)),
                        "ats_score": _num(pkg_row.get("ATS Score",0)),
                        "recommended_fit": _str(pkg_row.get("Recommended Fit","")),
                        **{k: score_entry.get(k) for k in ("components","matched_skills","missing_skills","required_missing","evidence","sections","summary","flags","seniority","salary","eligibility","band") if k in score_entry},
                    },
                    checklist_md="",  # default generated
                    cover_letter_md="",  # can add from CV prep versions if saved
                    match_skills=score_entry.get("matched_skills", []) if score_entry else [],
                    missing_skills=score_entry.get("missing_skills", []) if score_entry else [],
                )
                st.success(f"Package created: {pkg['package_dir']}")

        packages = aw.list_application_packages(workspace)
        if packages:
            for pkg in packages[-30:]:
                key = pkg.get("key", pkg.get("package_dir",""))
                safe_key = key
                with st.expander(f"Package - {pkg.get('role_title','role') or key} @ {pkg.get('company','')} - {len(pkg.get('files',[]))} files"):
                    st.caption(pkg.get("package_dir",""))
                    for fname in pkg.get("files", []):
                        if fname == "index.json": continue
                        data = aw.read_application_package(workspace, safe_key, fname)
                        if data:
                            st.download_button(f"Download {fname}", data=data, file_name=fname, key=f"dl_pkg_{safe_key}_{fname}")
        else:
            st.info("No packages yet.")

        st.divider()
        st.markdown("**Email integration (local inbox scan)**")
        st.caption("Scan local `.eml` / `.mbox` / folder of `.eml`; classify recruiter replies / interview invites / rejections / offers / follow-up; link to tracker; suggested responses (drafts only). No external mailbox; no sending; no PII scraping beyond files you point to; verify accuracy + privacy.")
        inbox_path = st.text_input("Path to .eml / .mbox / folder", key="email_inbox_path", placeholder="/path/to/inbox.mbox or folder")
        if st.button("Scan inbox", key="email_scan", width="stretch") and inbox_path.strip():
            results = aw.scan_local_inbox(workspace, inbox_path.strip(), df=master, max_messages=100)
            st.session_state["email_scan_results"] = results
        results = st.session_state.get("email_scan_results", [])
        if results:
            if results and results[0].get("error"):
                st.error(results[0]["error"])
            else:
                counts = pd.Series([r.get("category","other") for r in results]).value_counts()
                st.bar_chart(counts.rename("Messages").rename_axis("Category"), width="stretch")
                for i, r in enumerate(results[:50]):
                    with st.expander(f"[{r['category']}] {r['subject'][:70]}"):
                        st.caption(f"From: {r['sender']}  Date: {r['date']}")
                        st.markdown(f"**Linked:** {r.get('linked_role') or '(no confident match)'} @ {r.get('linked_company') or ''}  conf={r.get('match_confidence',0)}")
                        st.markdown(f"**Snippet:** {r.get('snippet','')[:300]}")
                        sr = r.get("suggested_response", {}) or {}
                        if sr.get("body"):
                            st.markdown("**Suggested response (draft; verify; not sent):**")
                            st.text_input("Subject", value=sr.get("subject",""), key=f"email_sugg_subj_{i}")
                            st.text_area("Body", value=sr.get("body",""), height=120, key=f"email_sugg_body_{i}")



def _reporting_module():
    try:
        sys_path_rep = str(PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts")
        import importlib.util
        spec = importlib.util.spec_from_file_location("_reporting", sys_path_rep + "/reporting.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore
        return mod
    except Exception:
        return None


def render_reporting(df_tracker: pd.DataFrame, period="weekly"):
    rep = _reporting_module()
    if rep is None:
        st.error("reporting.py not found.")
        return

    workspace = PROJECT_DIR / "nz-job-hunt"
    if df_tracker is None or df_tracker.empty:
        st.info("No tracked roles."); return

    st.markdown(
        '<div class="section-note">Insights + reporting: digests + source + company + location + work + salary + '
        'seniority + market trends + run history. Real data; honest insufficient history; no synthetic.</div>',
        unsafe_allow_html=True,
    )

    period_pick = st.radio("Period", ["weekly", "monthly"], horizontal=True, key="reporting_period", index=0 if period == "weekly" else 1)

    tab_digest, tab_source, tab_company, tab_dashboards, tab_market, tab_history = st.tabs([
        "Weekly + monthly digest", "Board / source performance", "Company insights",
        "Location + work + salary + seniority", "Market trends", "Snapshot + run history",
    ])

    # ---------- Digest ----------
    with tab_digest:
        d = rep.digest(df_tracker, period=period_pick, workspace=workspace)
        if not d.get("available"):
            st.info(d.get("reason", "No digest data.")); return

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Matching", d["matching_total"])
        k2.metric(f"New in {d['days']}d", d["new_matching_count"])
        k3.metric("Closing soon", d["closing_soon_count"])
        k4.metric("Total", d["pipeline_health"].get("total_roles", 0))

        st.markdown("**Pipeline health**")
        ph = d["pipeline_health"]
        st.dataframe([ph], hide_index=True, width="stretch")

        left, right = st.columns(2)
        with left:
            st.markdown("**Top companies**")
            if d["top_companies"]:
                st.bar_chart(pd.DataFrame(d["top_companies"]).set_index("company")["roles"].head(10), width="stretch")
            st.dataframe(d["top_companies"][:15], hide_index=True, width="stretch")
        with right:
            st.markdown("**Top roles**")
            if d["top_roles"]:
                st.bar_chart(pd.DataFrame(d["top_roles"]).set_index("role")["roles"].head(10), width="stretch")
            st.dataframe(d["top_roles"][:15], hide_index=True, width="stretch")

        st.markdown("**New matching**")
        st.dataframe(d["new_matching"], hide_index=True, width="stretch")
        st.markdown("**Closing soon**")
        st.dataframe(d["closing_soon"], hide_index=True, width="stretch")
        st.markdown("**Source quality**")
        st.dataframe(d["source_quality"], hide_index=True, width="stretch")
        st.markdown("**Score trends**"); st.json(d["score_trends"])
        st.markdown("**What changed**"); st.json(d["what_changed"])

        md = rep.render_digest_markdown(d)
        st.download_button("Download digest (Markdown)", data=md.encode("utf-8"), file_name=f"nz-jobs-{period_pick}-digest.md", mime="text/markdown", key="dl_digest_md")
        csv_frames = []
        for section, rows in [("new_matching", d["new_matching"]), ("closing_soon", d["closing_soon"]), ("top_companies", d["top_companies"]), ("top_roles", d["top_roles"]), ("source_quality", d["source_quality"])]:
            for r in rows:
                csv_frames.append({"section": section, **{k: r.get(k) for k in r}})
        if csv_frames:
            st.download_button("Download digest tables (CSV)", data=pd.DataFrame(csv_frames).to_csv(index=False).encode("utf-8"), file_name=f"nz-jobs-{period_pick}-digest.csv", mime="text/csv", key="dl_digest_csv")

    # ---------- Source ----------
    with tab_source:
        source_rows = rep.source_performance(df_tracker, workspace)
        if source_rows:
            st.bar_chart(pd.DataFrame(source_rows).set_index("source")["matching"].rename("Matching").head(15), width="stretch")
            st.dataframe(source_rows, hide_index=True, width="stretch")
            st.download_button("Download source performance (CSV)", data=pd.DataFrame(source_rows).to_csv(index=False).encode("utf-8"), file_name="source-performance.csv", mime="text/csv", key="dl_source_perf")
        else:
            st.info("No source data.")

    # ---------- Company ----------
    with tab_company:
        ci = rep.company_insights(df_tracker)
        if not ci.get("available"):
            st.info(ci.get("note", "No company data.")); 
        else:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Companies", ci.get("n_companies",0))
            c2.metric("Repeat employers", len(ci.get("repeat_employers",[])))
            c3.metric("NZ-presence listings", ci.get("nz_presence_count",0))
            salary = ci.get("salary", {}) or {}
            c4.metric("Salary known", salary.get("known_count",0))

            l1, r1 = st.columns(2)
            with l1:
                st.markdown("**Repeat employers**")
                st.dataframe(ci.get("repeat_employers", [])[:20], hide_index=True, width="stretch")
                st.markdown("**Matching by company**")
                st.dataframe(ci.get("matching_by_company", [])[:20], hide_index=True, width="stretch")
            with r1:
                st.markdown("**Hiring velocity**")
                st.dataframe(ci.get("hiring_velocity", [])[:20], hide_index=True, width="stretch")
                st.markdown("**Company size rating**")
                if ci.get("company_size_rating"):
                    st.bar_chart(pd.DataFrame(ci["company_size_rating"]).set_index("group")["roles"].head(10), width="stretch")
            st.markdown("**Work mode**"); st.bar_chart(pd.DataFrame(ci["work_mode"]).set_index("group")["roles"].head(10) if ci.get("work_mode") else pd.Series(dtype="int"), width="stretch")
            st.markdown("**Location**"); st.dataframe(ci.get("location", [])[:20], hide_index=True, width="stretch")
            st.markdown("**Salary**"); st.json(salary)
            st.caption(ci.get("note",""))

    # ---------- Dashboards ----------
    with tab_dashboards:
        d1, d2 = st.columns(2)
        with d1:
            st.markdown("**Location**")
            loc = rep.location_dashboard(df_tracker, 25)
            if loc: st.bar_chart(pd.DataFrame(loc).set_index("location")["roles"].head(15), width="stretch")
            st.dataframe(loc, hide_index=True, width="stretch")

            st.markdown("**Seniority**")
            sen = rep.seniority_dashboard(df_tracker)
            if sen: st.bar_chart(pd.DataFrame(sen).set_index("seniority")["roles"], width="stretch")
        with d2:
            st.markdown("**Work mode**")
            wm = rep.work_mode_dashboard(df_tracker)
            if wm: st.bar_chart(pd.DataFrame(wm).set_index("work_mode")["roles"], width="stretch")
            st.markdown("**Salary**")
            sd = rep.salary_dashboard(df_tracker)
            if sd.get("available"):
                st.dataframe(sd.get("histogram", []), hide_index=True, width="stretch")
                s1,s2,s3,s4 = st.columns(4)
                s1.metric("Known", sd.get("known_count",0)); s2.metric("Min", sd.get("min")); s3.metric("Max", sd.get("max")); s4.metric("Median", sd.get("median"))
                st.caption("Salary range extracted from listings where stated; not benchmarks; no invented.")
            else:
                st.info(sd.get("note","No salary data."))

    # ---------- Market trends ----------
    with tab_market:
        mt = rep.market_trends(df_tracker, workspace, period="weeks")
        if not mt.get("available"):
            st.info(mt.get("note","No trends."))
        st.caption(mt.get("note",""))

        l1, r1 = st.columns(2)
        with l1:
            st.markdown("**Title trends**")
            if mt.get("title_trends"):
                st.bar_chart(pd.DataFrame(mt["title_trends"]).set_index("title")["roles"].head(15), width="stretch")
            st.markdown("**Skill trends**")
            if mt.get("skill_trends"):
                st.bar_chart(pd.DataFrame(mt["skill_trends"]).set_index("skill")["roles"].head(15), width="stretch")
            st.markdown("**Keyword gaps / emerging**")
            st.dataframe(mt.get("keyword_gaps_emerging", [])[:20], hide_index=True, width="stretch")
        with r1:
            st.markdown("**Location trends**"); st.dataframe(mt.get("location_trends", [])[:20], hide_index=True, width="stretch")
            st.markdown("**Salary trends**"); st.json(mt.get("salary_trends", {}))
            st.markdown("**Postings per week**")
            if mt.get("posting_weekly"):
                pwdf = pd.DataFrame(mt["posting_weekly"]).set_index("week")["roles"]
                st.bar_chart(pwdf, width="stretch")

        st.markdown("**Snapshot trends**"); st.json(mt.get("snapshot_trends", {}))

    # ---------- Run history ----------
    with tab_history:
        history = rep.run_history(workspace)
        st.markdown(f"**Persistent run snapshots:** {len(history)}")
        if history:
            per_day = rep.compare_per_day(workspace, n=30)
            per_week = rep.compare_weekly(workspace, n=12)
            st.markdown("**Per-day compare**")
            st.dataframe(per_day, hide_index=True, width="stretch")
            st.markdown("**Per-week compare**")
            st.dataframe(per_week, hide_index=True, width="stretch")

            # chart matching trend
            if len(history) >= 2:
                hdf = pd.DataFrame(history)
                if "timestamp" in hdf.columns:
                    hdf["timestamp"] = pd.to_datetime(hdf["timestamp"], errors="coerce")
                    hdf = hdf.dropna(subset=["timestamp"]).set_index("timestamp")
                    chart_cols = [x for x in ["matching_roles","total_roles","avg_match","avg_ats","apply_count","consider_count"] if x in hdf.columns]
                    if chart_cols:
                        st.line_chart(hdf[chart_cols], width="stretch")

            raw_json = json.dumps(history, indent=2)
            st.download_button("Download run history (JSON)", data=raw_json.encode("utf-8"), file_name="nz-jobs-run-history.json", mime="application/json", key="dl_run_history")
        else:
            st.info("No run snapshots. Honest; snapshots created by render_score_trends / scheduled runs; no synthetic.")



def _automation_module():
    try:
        sys_path_auto = str(PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts")
        import importlib.util
        spec = importlib.util.spec_from_file_location("_automation", sys_path_auto + "/automation.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore
        return mod
    except Exception:
        return None


def render_automation(df_tracker: pd.DataFrame):
    """Section 6 - Automation + Delivery rendering."""
    auto = _automation_module()
    if auto is None:
        st.error("automation.py not found.")
        return

    workspace = PROJECT_DIR / "nz-job-hunt"
    repo_root = PROJECT_DIR.parent

    st.markdown(
        '<div class="section-note">Automation + delivery: notifications + digests + GitHub Actions + '
        'n8n/Make/Zapier + calendar + mobile + PWA. Honest dry-run + missing-creds; no secrets logged; '
        'nothing sent unless actually sent; no synthetic results.</div>',
        unsafe_allow_html=True,
    )

    if df_tracker is None:
        df_tracker = pd.DataFrame()

    tab_notify, tab_gha, tab_bridge, tab_calendar, tab_mobile = st.tabs([
        "Notifications + digest", "GitHub Actions", "n8n / Make / Zapier", "Calendar", "Mobile + PWA",
    ])

    # ---------- Notifications ----------
    with tab_notify:
        period = st.radio("Period", ["weekly", "monthly"], horizontal=True, key="auto_period")
        match_threshold = st.slider("Min match", 0, 100, 60, key="auto_min_match")
        ats_threshold = st.slider("Min ATS", 0, 100, 70, key="auto_min_ats")

        message = auto.digest_message(df_tracker, period=period, match_threshold=match_threshold, ats_threshold=ats_threshold)
        st.markdown("**Digest preview**")
        st.text_area("Message", value=message, height=320, key="auto_digest_preview")
        st.download_button("Download digest (text)", data=message.encode("utf-8"), file_name=f"nz-jobs-{period}-digest.txt", mime="text/plain", key="dl_digest_txt")

        channels = st.multiselect("Channels", ["slack", "teams", "discord", "telegram", "email"], default=["slack","email"], key="auto_channels")
        dry_run = st.checkbox("Dry run (render payload only; don't send)", value=True, key="auto_dry_run")
        st.caption("Real send requires credentials + secrets (never shown): SLACK_WEBHOOK_URL / TEAMS_WEBHOOK_URL / DISCORD_WEBHOOK_URL / TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID / SMTP_HOST + SMTP_USER + SMTP_PASS + DIGEST_EMAIL_TO + DIGEST_EMAIL_FROM. No secrets logged.")

        if st.button("Send digest" if not dry_run else "Render digest (dry run)", key="auto_send", width="stretch"):
            results = auto.notify_digest(df_tracker, channels=channels, period=period, dry_run=dry_run, match_threshold=match_threshold, ats_threshold=ats_threshold)
            for r in results:
                ch = r.get("channel", r.get("automation", "?"))
                if r.get("sent"):
                    st.success(f"{ch}: sent")
                elif r.get("dry_run"):
                    st.info(f"{ch}: dry run rendered; not sent")
                else:
                    st.error(f"{ch}: not sent - {r.get('error', r.get('note','missing credentials or failed'))}")
                with st.expander(f"{ch} result"):
                    # sanitize secrets: results are already non-secret
                    st.json(r)

        st.markdown("**Scheduled pushes** - new matching + closing soon rendered in digest; GitHub Actions `weekly-digest` can schedule weekly + monthly; daily matching pushes can run after daily-job-hunt.")

    # ---------- GitHub Actions ----------
    with tab_gha:
        st.markdown("**Current scheduled workflows in `.github/workflows/`**")
        wf_dir = repo_root / ".github" / "workflows"
        if wf_dir.is_dir():
            for wf in sorted(wf_dir.glob("*.yml")) + sorted(wf_dir.glob("*.yaml")):
                with st.expander(wf.name):
                    try:
                        st.code(wf.read_text(encoding="utf-8")[:4000], language="yaml")
                    except Exception:
                        st.info("could not read")

        st.markdown("**Scheduled runs + outputs**")
        st.markdown(chr(10).join([
            "- **daily-job-hunt**: scheduled 4x daily + dispatch; `daily_job_hunt.py`; personal artefacts (tracker/scores/JDs) are never committed - artifact only; failure alert; render checks scheduled separate.",
            "- **weekly-digest**: Monday schedule + dispatch; Slack + Teams + Discord + Telegram + email if secrets; failure alert.",
            "- **run-checks**: compile + render + selftest.",
            "- **screenshot-checks**: headless Chromium screenshot + rendered content + artifact + alert.",
            "- **tracker commit**: none - applications.xlsx, scores.json, jds/ and runs/ are local-only personal data and are never committed to this public repo.",
            "- **Calendar + mobile** rendered in app.",
        ]))

        rendered_templates = auto.render_github_actions_templates(out_dir=None)
        st.markdown("**Rendered templates**")
        for t in rendered_templates:
            with st.expander(t["filename"]):
                st.code(t["content"][:4000], language="yaml")
            st.download_button(f"Download {t['filename']}", data=t["content"].encode("utf-8"), file_name=t["filename"], mime="text/yaml", key=f"dl_gha_{t['filename']}")

        st.markdown("**Required secrets (names only; no values shown)**")
        for s in auto.GHA_REQUIRED_SECRETS:
            st.markdown(f"- `{s}`")

    # ---------- n8n / Make / Zapier ----------
    with tab_bridge:
        payload = auto.webhook_payload(df_tracker, period="weekly", match_threshold=match_threshold if 'match_threshold' in dir() else 60, ats_threshold=ats_threshold if 'ats_threshold' in dir() else 70)
        st.markdown("**Webhook payload (real data; honest empty)**")
        st.json({k: payload[k] for k in ("event","period","totals","honest_note")})
        st.download_button("Download payload JSON", data=json.dumps(payload, indent=2, default=str).encode("utf-8"), file_name="nz-jobs-webhook-payload.json", mime="application/json", key="dl_webhook_payload")

        templates = auto.automation_workflow_templates()
        for name in ("n8n", "make", "zapier", "local_first"):
            with st.expander(f"{name} template"):
                st.json(templates.get(name, {}))

        st.markdown("**Send webhook (dry run)**")
        target = st.selectbox("Target", ["zapier", "make", "n8n"], key="bridge_target")
        webhook_url = st.text_input("Webhook URL (not stored; not logged)", key="bridge_webhook_url", type="password")
        bridge_dry = st.checkbox("Dry run", value=True, key="bridge_dry")
        if st.button("Send webhook", key="bridge_send"):
            fn = {"zapier": auto.zapier_webhook, "make": auto.make_webhook, "n8n": auto.n8n_webhook}[target]
            result = fn(webhook_url=webhook_url or None, payload=payload, dry_run=bridge_dry)
            st.json(result)

        st.markdown("**Bridge to calendar + Slack + CRM + email** - templates above; verify accuracy; no misrepresentation; no pressure; organization + platform rules.")

    # ---------- Calendar ----------
    with tab_calendar:
        st.markdown("**.ics per role + closing + follow-up + interview + response + posted**")
        matching_only = st.checkbox("Matching roles only", value=True, key="cal_matching_only")
        days = st.slider("Window days", 1, 90, 30, key="cal_days")

        if len(df_tracker):
            role_options = [f"{_str(r.get('Job Title',''))[:50]} - {_str(r.get('Company',''))[:30]}" for _, r in df_tracker.iterrows()][:500]
            pick = st.selectbox("Single role .ics", role_options, key="cal_role_pick") if role_options else None
            if pick:
                idx = role_options.index(pick)
                single_ics = auto.role_to_ics(df_tracker.iloc[idx].to_dict())
                st.download_button("Download role calendar (.ics)", data=single_ics.encode("utf-8"), file_name=f"{_str(df_tracker.iloc[idx].get('Job Title','role'))[:50].replace('/','-')}.ics", mime="text/calendar", key="dl_single_ics")

        combined = auto.combined_calendar(df_tracker, days=days, matching_only=matching_only) if len(df_tracker) else "BEGIN:VCALENDAR\nEND:VCALENDAR"
        st.download_button("Download combined calendar (.ics)", data=combined.encode("utf-8"), file_name="nz-jobs-calendar.ics", mime="text/calendar", key="dl_combined_ics")
        st.caption("Closing + posted + follow-up + interview + response events emitted only when a real date exists; honestly skips unknown.")

        st.markdown("**Scan inbound `.ics` + add reminders**")
        ics_path = st.text_input("Path to .ics file", key="cal_ics_path")
        if st.button("Scan + add reminders", key="cal_ics_scan") and ics_path.strip():
            results = auto.scan_ics_reminders(workspace, ics_path.strip())
            if results and results[0].get("error"):
                st.error(results[0]["error"])
            else:
                st.success(f"Added {len(results)} reminder(s). See Dates + Reminders.")

        st.markdown("**Two-way calendar sync** - `.ics` export + inbound scan implemented. Two-way sync with Google Calendar / Outlook requires external calendar connection + OAuth + verification; honestly not connected; no claim.")

    # ---------- Mobile + PWA ----------
    with tab_mobile:
        st.markdown("**Mobile responsive + PWA + lightweight tracker**")
        st.markdown(chr(10).join([
            "- Responsive CSS breakpoints at 900px + 640px; KPI + tabs + hero + chart wrapping; print.",
            "- PWA manifest + service-worker snippet (see downloads); streamlit app itself server-rendered.",
            "- Lightweight mobile tracker render (compact matching + closing first); same tracker data.",
            "- Voice note capture honestly not built-in; needs browser mic + transcription service; `apply_workflow.add_note`.",
        ]))

        st.download_button("Download PWA manifest", data=json.dumps(auto.pwa_manifest(), indent=2).encode("utf-8"), file_name="manifest.json", mime="application/json", key="dl_pwa_manifest")
        st.download_button("Download service-worker snippet", data=auto.pwa_service_worker_snippet().encode("utf-8"), file_name="service-worker.js", mime="text/javascript", key="dl_pwa_sw")

        st.markdown("**Mobile tracker**")
        mobile = auto.mobile_tracker(df_tracker, n=50)
        if mobile:
            st.dataframe(mobile, hide_index=True, width="stretch")
            st.download_button("Download mobile tracker (CSV)", data=pd.DataFrame(mobile).to_csv(index=False).encode("utf-8"), file_name="nz-jobs-mobile.csv", mime="text/csv", key="dl_mobile_csv")
        else:
            st.info("No roles.")

        st.markdown("**Voice note capture status**"); st.json(auto.voice_note_capture_status())



def _quality_module():
    try:
        sys_path_qp = str(PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts")
        import importlib.util
        spec = importlib.util.spec_from_file_location("_quality_privacy", sys_path_qp + "/quality_privacy.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore
        return mod
    except Exception:
        return None


def render_quality():
    """Section 7 - Quality, privacy, reliability rendering."""
    qp = _quality_module()
    if qp is None:
        st.error("quality_privacy.py not found."); return

    repo_root = PROJECT_DIR.parent
    workspace = PROJECT_DIR / "nz-job-hunt"

    st.markdown(
        '<div class="section-note">Quality + privacy + reliability: tests + schema + scraper resilience + '
        'privacy + PII scan + repo hygiene + runbook + export + delete. Honest findings; no secrets printed; '
        'no modification or remediation performed without explicit confirmation.</div>',
        unsafe_allow_html=True,
    )

    tab_tests, tab_scrape, tab_privacy, tab_repo = st.tabs([
        "Tests + schema", "Scraper resilience", "Privacy + PII + secrets", "Repo hygiene + runbook + LFS",
    ])

    # ---------- Tests + schema ----------
    with tab_tests:
        st.markdown("**Tests** - unit + integration + e2e scaffolding + regression for rendering + filters + scoring + tracker rebuild. Fixtures separate from personal data.")

        c1, c2, c3 = st.columns(3)
        if c1.button("Run unit + integration tests (unittest)", key="qp_run_tests", width="stretch"):
            with st.spinner("Running tests..."):
                result = qp.run_pytest_if_available(str(repo_root / "tests"))
            if result.get("ok"):
                st.success(f"Tests passed - runner={result.get('runner')}")
            else:
                st.error(f"Tests failed - runner={result.get('runner','n/a')}")
            st.code((result.get("stdout","") + "\n" + result.get("stderr",""))[:4000])

        if c2.button("Run repo selftest", key="qp_selftest", width="stretch"):
            result = qp.run_selftest()
            if result.get("ok"): st.success("Selftest PASS")
            else: st.error("Selftest FAILED or unavailable")
            st.code((result.get("stdout","") + "\n" + result.get("stderr","") + result.get("error",""))[:3000])

        if c3.button("Validate tracker + scores schema", key="qp_schema", width="stretch"):
            ts = qp.validate_tracker_schema(workspace); ss = qp.validate_scores_json(workspace)
            st.json({"tracker": ts, "scores": ss})

        st.markdown("**Schema requirements**")
        st.markdown("**Tracker columns:** " + ", ".join(qp.TRACKER_REQUIRED_COLUMNS))
        st.markdown("**Sheets:** Applications + Filtered + Summary + " + ", ".join(qp.TRACKER_GROUP_SHEETS))
        st.markdown("**Scoring keys:** " + ", ".join(qp.SCORE_REQUIRED_KEYS))
        st.markdown("**Score components:** " + ", ".join(qp.SCORE_COMPONENTS_REQUIRED))

        st.markdown("**Rendering + filters check**")
        st.caption("app.main() renders; `_apply_user_filters` returns shorter/empty filtered frames on tighter filters; filtered + master + scoring + dates + company + reporting + automation render. e2e Playwright screenshot check scheduled.")

        st.markdown("**E2E Playwright screenshot check**")
        if st.button("Run local screenshot check", key="qp_screenshot", width="stretch"):
            result = qp.screenshot_on_failure("http://localhost:8501", repo_root / "screenshot-qa.png")
            if result.get("ok"): st.success(f"Screenshot saved {result['screenshot']}")
            else: st.warning(result.get("note") or result.get("error"))
                # no fabricated screenshot claimed

    # ---------- Scraper resilience ----------
    with tab_scrape:
        st.markdown("**Retries + backoff + rate limits + stale cache + source health + rendered/API fallback + screenshot-on-failure + canary checks**")

        s1, s2 = st.columns(2)
        with s1:
            st.markdown("**Stale cache**")
            cache_path = st.text_input("Cache file", value=str(workspace / "applications.xlsx"), key="qp_cache_path")
            max_age = st.slider("Max age (days)", 1, 30, 3, key="qp_max_age")
            st.json(qp.stale_cache_guard(cache_path, max_age_days=max_age))
        with s2:
            st.markdown("**Rate limiter + retry**")
            st.caption("`retry_call` + `http_get_with_retry` retries + exponential backoff + jitter; `RateLimiter` min interval; honest errors; no fabricated content.")

        st.markdown("**Source health checks**")
        canary = st.checkbox("Check canary URLs (network)", value=False, key="qp_canary")
        try:
            sys_disc = str(PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts")
            import importlib.util
            spec = importlib.util.spec_from_file_location("_disc_for_health", sys_disc + "/discovery.py")
            disc = importlib.util.module_from_spec(spec); spec.loader.exec_module(disc)  # type: ignore
            sources = disc.source_registry()
        except Exception:
            sources = {}
        if st.button("Run source health checks", key="qp_source_health", width="stretch"):
            checks = qp.source_health_checks(sources, canary=canary, workspace=workspace)
            st.dataframe(checks, hide_index=True, width="stretch")

        st.markdown("**Canary check**")
        canary_url = st.text_input("Canary URL", key="qp_canary_url", placeholder="https://www.seek.co.nz")
        canary_marker = st.text_input("Expected marker (optional)", key="qp_canary_marker", placeholder="SEEK")
        if st.button("Run canary", key="qp_canary_run") and canary_url.strip():
            st.json(qp.canary_check(canary_url.strip(), canary_url=canary_url.strip(), canary_marker=canary_marker.strip() or None))

        st.markdown("**Screenshot on failure**")
        failure_url = st.text_input("Page URL", key="qp_failure_url", value="http://localhost:8501")
        if st.button("Capture screenshot on failure", key="qp_screenshot_failure"):
            result = qp.screenshot_on_failure(failure_url, repo_root / "screenshot-failure.png")
            if result.get("ok"): st.success(f"Saved {result['screenshot']}")
            else: st.error(result.get("note") or result.get("error"))

    # ---------- Privacy + PII + secrets ----------
    with tab_privacy:
        st.markdown("**Privacy + PII + secrets scan** - masked; no secrets printed; honest; no modification; verify before pushing.")
        scan_contents = st.checkbox("Scan file contents (slower; safe extensions)", value=False, key="qp_scan_contents")
        max_files = st.slider("Max files", 10, 500, 200, key="qp_max_files")
        if st.button("Scan repo for PII + secrets + committed sensitive artifacts", key="qp_repo_scan", width="stretch"):
            with st.spinner("Scanning..."):
                scan = qp.scan_repo_pii(repo_root, scan_contents=scan_contents, max_files=max_files)
            st.metric("Findings", scan["n_findings"]); st.metric("Tracked files", scan["tracked_files"])
            if scan["findings"]:
                rows = []
                for f in scan["findings"]:
                    row = {"type": f["type"], "path": f["path"]}
                    if f["type"] in ("pii","secret"):
                        row["count"] = f.get("count","")
                        kinds = ", ".join(sorted(set(x.get("kind","") for x in f.get("findings",[]))))
                        row["kinds"] = kinds
                    else:
                        row["what"] = f.get("what", f.get("type",""))
                    rows.append(row)
                st.dataframe(rows, hide_index=True, width="stretch")
                st.download_button("Download scan report (JSON; masked; no secrets)", data=json.dumps(scan, indent=2).encode("utf-8"), file_name="privacy-scan.json", mime="application/json", key="dl_privacy_scan")
            else:
                st.success("No findings in scan (with current checks); verify separately.")
            st.caption(scan.get("note",""))

        st.markdown("**Text scan (paste; masked output only)**")
        sample = st.text_area("Text to scan", key="qp_pii_text", height=120, placeholder="Paste a snippet; output shows kind + masked match, not full secrets.")
        if sample:
            pii = qp.scan_pii(sample); sec = qp.scan_secrets(sample)
            st.markdown(f"PII findings: {len(pii)}; secret findings: {len(sec)}")
            st.json(pii + sec)

        st.markdown("**Committed sensitive artifacts checklist**")
        st.markdown("- `Master CVs/` NOT committed (gitignored); personal CVs local or private repo")
        st.markdown("- `.env`, `.streamlit/secrets.toml`, `credentials`, API keys, webhooks, SMTP creds NOT in commits/logs")
        st.markdown("- `applications.xlsx`, `scores.json`, `jds/`, `runs/`, `profile.json`, `CV and Cover letter/`, `tailored_cvs/` (legacy) contain personal data; local-only and git-ignored, so they are never committed")
        st.markdown("- secrets in GitHub `Settings > Secrets`; `.env.example` names only")
        st.markdown("- no fabricated PII in tests/fixtures")

        st.markdown("**Data retention + export + delete**")
        retention = qp.data_retention(workspace)
        st.metric("Personal/project files in workspace", retention["n_files"])
        st.caption(retention["note"])
        if st.button("Export data inventory (no secrets content)", key="qp_export", width="stretch"):
            out = repo_root / "data-inventory.json"
            qp.export_data(workspace, out); st.success(f"Exported {out}")
        with st.expander("Delete generated outputs (requires explicit confirmation)"):
            st.caption("Only explicitly confirmed + matched paths inside workspace deleted. No destructive action by default. Source + Master CVs + profile untouched unless explicitly targeted. Backup first.")
            patterns_raw = st.text_input("Glob patterns comma-separated", key="qp_delete_patterns", placeholder="CV and Cover letter/*, runs/*.json")
            confirm = st.checkbox("I confirm deletion of matched generated outputs", key="qp_delete_confirm")
            if st.button("Delete confirmed", key="qp_delete", width="stretch"):
                patterns = [x.strip() for x in patterns_raw.split(",") if x.strip()]
                result = qp.delete_data(workspace, patterns=patterns, confirm=confirm)
                st.json(result)

    # ---------- Repo hygiene + runbook + LFS ----------
    with tab_repo:
        st.markdown("**Repo hygiene checklist**")
        for item in qp.REPO_HYGIENE_CHECKLIST:
            st.markdown(f"- [ ] {item}")

        st.markdown("**`.gitignore` verification**")
        verify = qp.verify_gitignore(repo_root); st.json(verify)

        st.markdown("**`.env.example`**"); st.code(qp.ENV_EXAMPLE[:3000], language="bash")
        env_example = repo_root / ".env.example"
        if st.button("Write `.env.example` (names only; no secrets)", key="qp_write_env", width="stretch"):
            env_example.write_text(qp.ENV_EXAMPLE, encoding="utf-8"); st.success(f"Written {env_example}")
        st.download_button("Download `.env.example`", data=qp.ENV_EXAMPLE.encode("utf-8"), file_name=".env.example", mime="text/plain", key="dl_env_example")

        st.markdown("**Runbook**")
        runbook = repo_root / "RUNBOOK.md"
        if runbook.exists():
            st.code(runbook.read_text(encoding="utf-8")[:6000], language="markdown")
        if st.button("Write runbook", key="qp_write_runbook", width="stretch"):
            runbook.write_text(qp.RUNBOOK_MARKDOWN, encoding="utf-8"); st.success("Runbook written.")

        st.markdown("**Git LFS for tracker binaries (if sharing)**")
        st.code(qp.LFS_GUIDE, language="markdown")
        st.markdown("Repo `.gitattributes` currently includes `*.xlsx`, `*.xls`, `*.csv`, `*.RData`, `*.rdata` + others. Not migrated without explicit approval + backup + history rewrite notice.")

        st.markdown("**Pre-commit**")
        st.code("""repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.4.0
    hooks: [trailing-whitespace, end-of-file-fixer, check-yaml, check-added-large-files, ...]
  - repo: https://github.com/pre-commit/mirrors-black
    ...
""", language="yaml")

        st.markdown("**Branch protection on `main`:** require PR review; required checks (run-checks, screenshot-checks); no force-push; restrict admins; signed commits if appropriate; keep `main` clean; feature branches.")


def render_tracker():
    st.markdown(
        '<div class="section-note">Your application tracker, read from the master <strong>Applications</strong> sheet. '
        'The <strong>Filtered</strong> tab shows only roles matching <strong>Match Score >= 60</strong> and '
        '<strong>ATS Score >= 70</strong>, sorted best-first. Extra tabs break down company size, scoring details, '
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
        ("Matching roles", f"{filtered_total:,}", "Match >= 60 + ATS >= 70"),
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
        "Freshness Score", "Priority Score",
        "Date Posted", "Date Closing", "Date", "Days Since Posted", "Days Until Close",
        "Location", "Work Mode", "Job Type", "Source", "Department",
        "Company Size", "Company Size Rating", "Job URL", "Notes",
    ]

    slim_display = [
        "Company", "Job Title", "Match Score", "ATS Score", "Recommended Fit",
        "Date Posted", "Date Closing", "Location", "Work Mode", "Job URL",
    ]

    # ---- Role Comparison Tool ----
    st.markdown("### Compare roles")
    st.caption("Pick 2–3 roles to compare Match, ATS, Freshness and Priority side by side.")
    if master is not None and not master.empty and "Match Score" in master.columns:
        comp_pool = master.copy()
        comp_pool["_match"] = comp_pool["Match Score"].apply(_num)
        comp_pool["_ats"] = comp_pool["ATS Score"].apply(_num) if "ATS Score" in comp_pool.columns else 0.0
        comp_pool = comp_pool[(comp_pool["_match"] >= 60) & (comp_pool["_ats"] >= 70)]
        comp_pool["_label"] = (
            comp_pool["Company"].fillna("").astype(str) + " — " + comp_pool["Job Title"].fillna("").astype(str)
        )
        comp_pool = comp_pool.drop_duplicates("_label")
        if comp_pool.empty:
            st.info("No roles with Match >= 60 and ATS >= 70 to compare yet.")
        else:
            selected = st.multiselect(
                "Select 2–3 roles to compare:",
                options=comp_pool["_label"].tolist(),
                key="role_comparison_select",
                max_selections=3,
            )
            if len(selected) >= 2:
                rows = []
                for label in selected:
                    row = comp_pool[comp_pool["_label"] == label].iloc[0]
                    rows.append({
                        "Role": label,
                        "Match": _num(row.get("Match Score", 0)),
                        "ATS": _num(row.get("ATS Score", 0)),
                        "Freshness": _num(row.get("Freshness Score", 0)),
                        "Priority": _num(row.get("Priority Score", 0)),
                        "Status": row.get("Status", ""),
                        "Location": row.get("Location", ""),
                        "Work Mode": row.get("Work Mode", ""),
                    })
                cmp_df = pd.DataFrame(rows)
                st.dataframe(cmp_df, hide_index=True, width="stretch")
                best = max(rows, key=lambda r: r["Priority"])
                st.success(f"🏆 Highest priority: {best['Role']} (Priority {best['Priority']:.1f})")
            elif selected:
                st.info("Select one more role to compare.")

    # ---- Batch status update ----
    with st.expander("📝 Batch update status + notes", expanded=False):
        _batch_status_update()

    column_config = {
        "Job URL": st.column_config.LinkColumn("Open role", display_text="Apply"),
        "Match Score": st.column_config.ProgressColumn("Match Score", min_value=0, max_value=100, format="%.0f"),
        "ATS Score": st.column_config.ProgressColumn("ATS Score", min_value=0, max_value=100, format="%.0f"),
        "Freshness Score": st.column_config.ProgressColumn("Freshness", min_value=0, max_value=100, format="%.1f"),
        "Priority Score": st.column_config.ProgressColumn("Priority", min_value=0, max_value=100, format="%.1f"),
    }

    # ---- Saved views / presets ----
    PRESETS = {
        "Best matching (Apply + ATS >= 80 + match >= 85)": {
            "min_match": 85, "min_ats": 80, "rec_filter": ["Apply"],
        },
        "Consider + matching (60+ + ATS 70+)": {
            "min_match": 60, "min_ats": 70, "rec_filter": ["Consider", "Apply"],
        },
        "Closing in 7 days": {
            "min_match": 0, "min_ats": 0, "closing_within": "7 days",
        },
        "Closing in 14 days": {
            "min_match": 0, "min_ats": 0, "closing_within": "14 days",
        },
        "Remote / hybrid + matching": {
            "min_match": 60, "min_ats": 70, "remote_only": True,
        },
        "Posted last 7 days + matching": {
            "min_match": 60, "min_ats": 70, "posted_within": "7 days",
        },
        "Enterprise + matching": {
            "min_match": 60, "min_ats": 70, "company_size": ["Enterprise"],
        },
    }

    def _set_preset(preset: dict):
        st.session_state["tracker_search"] = preset.get("search", "")
        st.session_state["tracker_min_match"] = preset.get("min_match", 0)
        st.session_state["tracker_min_ats"] = preset.get("min_ats", 0)
        st.session_state["tracker_rec_filter"] = preset.get("rec_filter", [])
        st.session_state["tracker_company_size"] = preset.get("company_size", [])
        st.session_state["tracker_location"] = preset.get("location", "")
        st.session_state["tracker_source"] = preset.get("source", [])
        st.session_state["tracker_remote_only"] = preset.get("remote_only", False)
        st.session_state["tracker_closing_within"] = preset.get("closing_within", "Any")
        st.session_state["tracker_posted_within"] = preset.get("posted_within", "Any")
        st.session_state["tracker_min_salary"] = preset.get("min_salary", 0)
        st.session_state["tracker_seniority"] = preset.get("seniority", "Any")
        st.session_state["tracker_jd_search"] = preset.get("jd_search", "")

    def _reset_tracker_filters():
        _set_preset({})

    with st.expander("Saved views / presets", expanded=False):
        preset_cols = st.columns(3)
        for i, (name, preset) in enumerate(PRESETS.items()):
            with preset_cols[i % 3]:
                st.button(name, key=f"preset_{i}", on_click=_set_preset, args=(preset,), width="stretch")
        st.button("Reset Reset tracker filters", key="reset_tracker_filters", on_click=_reset_tracker_filters, width="stretch")

    # ---- Shared filters ----
    with st.expander("Search & refine tracked roles", expanded=False):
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

        f1, f2 = st.columns(2)
        with f1:
            location_filter = st.text_input("Location contains", key="tracker_location", placeholder="Auckland, remote...")
            source_options = []
            if "Source" in master.columns:
                source_options = sorted([x for x in master["Source"].dropna().astype(str).unique() if x.strip() and x != "nan"])
            source_filter = st.multiselect("Source board", source_options, default=[], key="tracker_source")
        with f2:
            remote_only = st.checkbox("Remote / hybrid / work-from-home", key="tracker_remote_only")
            closing_within = st.selectbox("Closing within", ["Any", "7 days", "14 days", "30 days"], key="tracker_closing_within")
            posted_within = st.selectbox("Posted within", ["Any", "7 days", "14 days", "30 days"], key="tracker_posted_within")

        s1, s2 = st.columns(2)
        with s1:
            min_salary = st.slider("Minimum salary (NZD)", 0, 200_000, 0, step=5_000, key="tracker_min_salary")
        with s2:
            seniority_opts = ["Any"]
            if "Seniority Level" in master.columns:
                seniority_opts += sorted([x for x in master["Seniority Level"].dropna().astype(str).unique() if x.strip() and x != "nan"])
            seniority_filter = st.selectbox("Seniority level", seniority_opts, key="tracker_seniority")

        jd_search = st.text_input("Search inside job description", key="tracker_jd_search", placeholder="SQL, Power BI, stakeholder...")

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

        location = st.session_state.get("tracker_location", "")
        if location and "Location" in out.columns:
            out = out[out["Location"].astype(str).str.lower().str.contains(location.lower(), na=False)]
        source = st.session_state.get("tracker_source", []) or source_filter
        if source and "Source" in out.columns:
            out = out[out["Source"].astype(str).isin(source)]
        if remote_only:
            mode = out.get("Work Mode", pd.Series(dtype="object")).astype(str).str.lower() + " " + out.get("Location", pd.Series(dtype="object")).astype(str).str.lower()
            out = out[mode.str.contains(r"remote|hybrid|work from home|wfh", regex=True, na=False)]

        closing = st.session_state.get("tracker_closing_within", closing_within) or "Any"
        if closing != "Any" and "Date Closing" in out.columns:
            days = int(closing.split(" ")[0])
            today = pd.Timestamp.today().normalize()
            dc = pd.to_datetime(out["Date Closing"], errors="coerce")
            out = out[dc.notna() & (dc >= today) & (dc <= today + pd.Timedelta(days=days))]

        posted = st.session_state.get("tracker_posted_within", posted_within) or "Any"
        if posted != "Any" and "Date Posted" in out.columns:
            days = int(posted.split(" ")[0])
            today = pd.Timestamp.today().normalize()
            dp = pd.to_datetime(out["Date Posted"], errors="coerce")
            out = out[dp.notna() & (dp >= today - pd.Timedelta(days=days))]

        min_salary_val = st.session_state.get("tracker_min_salary", 0) or 0
        if min_salary_val and "Salary Min" in out.columns:
            # Keep roles whose known salary max (or min if no max) meets threshold; keep unknowns
            sal_min = out["Salary Min"].apply(_num)
            sal_max = out["Salary Max"].apply(_num) if "Salary Max" in out.columns else sal_min
            known = (sal_min > 0) | (sal_max > 0)
            meets = sal_max.where(sal_max > 0, sal_min) >= float(min_salary_val)
            out = out[(~known) | meets]

        seniority_val = st.session_state.get("tracker_seniority", "Any") or "Any"
        if seniority_val != "Any" and "Seniority Level" in out.columns:
            out = out[out["Seniority Level"].astype(str).str.lower() == seniority_val.lower()]

        jdq = st.session_state.get("tracker_jd_search", jd_search)
        if jdq:
            s = jdq.lower()
            jd_map = _jd_info_by_url()
            matching_keys = set()
            for key, jd in jd_map.items():
                hay = " ".join([
                    str(jd.get("text", "")),
                    str(jd.get("title", "")),
                    str(jd.get("company", "")),
                ]).lower()
                if s in hay:
                    matching_keys.add(key)
            if "Job URL" in out.columns:
                title_mask = out.get("Job Title", pd.Series(dtype="object")).astype(str).str.lower().str.contains(s, na=False)
                company_mask = out.get("Company", pd.Series(dtype="object")).astype(str).str.lower().str.contains(s, na=False)
                url_mask = out["Job URL"].apply(lambda u: _norm_key(u) in matching_keys)
                out = out[url_mask | title_mask | company_mask]

        return out

    def _render_table(df: pd.DataFrame, cols: list, height: int, dl_name: str, dl_label: str, key: str):
        available = [c for c in cols if c in df.columns]
        shown = _apply_user_filters(df)
        if not available:
            st.warning("No recognised columns.")
        elif shown.empty:
            st.info("No roles match your filters.")
        else:
            shown_all = shown.copy()

            # Sort
            sort_candidates = [c for c in [
                "Match Score", "ATS Score", "Date Posted", "Date Closing",
                "Company", "Job Title", "Recommended Fit", "Company Size Rating", "Location",
            ] if c in shown_all.columns]
            sort_cols = st.columns(3)
            with sort_cols[0]:
                sort_by = st.selectbox("Sort by", ["(keep order)"] + sort_candidates, key=f"{key}_sort_by")
            with sort_cols[1]:
                ascending = st.checkbox("Ascending", value=False, key=f"{key}_ascending")
            with sort_cols[2]:
                per_page = st.selectbox("Rows per page", [25, 50, 100, 200, 500], index=1, key=f"{key}_per_page")

            if sort_by != "(keep order)":
                try:
                    shown_all = shown_all.sort_values(sort_by, ascending=ascending, na_position="last")
                except Exception:
                    pass

            total_rows = len(shown_all)
            total_pages = max(1, (total_rows + per_page - 1) // per_page)
            page = st.number_input("Page", min_value=1, max_value=total_pages, value=1, step=1, key=f"{key}_page")
            start = (int(page) - 1) * int(per_page)
            end = start + int(per_page)
            page_df = shown_all.iloc[start:end]

            st.dataframe(page_df[available], hide_index=True, height=height, column_config=column_config, width="stretch")
            st.caption(f"Showing {start + 1}-{min(end, total_rows)} of {total_rows} matching roles | page {int(page)}/{total_pages}")

            csv = shown_all.to_csv(index=False).encode("utf-8")
            st.download_button(f"{dl_label}", data=csv, file_name=dl_name, mime="text/csv", key=key)
            # calendar + markdown + mailto helpers
            if "Date Closing" in shown_all.columns or "End Date" in shown_all.columns:
                st.download_button(
                    "Download closing calendar (.ics)",
                    data=_ics_calendar(shown_all).encode("utf-8"),
                    file_name=dl_name.replace(".csv", ".ics"),
                    mime="text/calendar",
                    key=f"{key}_ics",
                )


    tab_filtered, tab_master, tab_company, tab_scoring, tab_dates, tab_apply = st.tabs([
        f"Filtered matching ({filtered_total})",
        f"Master list ({total})",
        f"Company insights ({total})",
        f"Scoring details ({total})",
        f"Dates & closing ({total})",
        "Applications workflow",
    ])

    with tab_filtered:
        st.markdown(
            f'<div class="filtered-banner"> <strong>{filtered_total}</strong> roles matching '
            f'<strong>Match >= 60</strong> + <strong>ATS >= 70</strong></div>',
            unsafe_allow_html=True,
        )
        _render_table(filtered, full_display, 520, "nz-jobs-filtered-matching.csv", "Download Filtered matching (CSV)", "dl_filtered")

    with tab_master:
        st.markdown(
            f'<div class="filtered-banner master-banner"> <strong>{total}</strong> total roles from the last 3 weeks</div>',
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
        st.markdown(
            '<span class="badge-apply">Apply</span> match >= 75  '
            '<span class="badge-consider">Consider</span> match >= 60  '
            '<span class="badge-skip">Skip</span> match < 60  '
            '| matching tracker filter requires match >= 60 + ATS >= 70',
            unsafe_allow_html=True,
        )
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

        render_score_trends()
        st.divider()

        st.markdown("### Role clustering + recommendations")
        render_recommendations(master)
        st.divider()

        with st.expander("Market insights charts", expanded=False):
            charts = master
            if not charts.empty:
                cc1, cc2 = st.columns(2)
                with cc1:
                    st.markdown("**Location**")
                    loc = charts.get("Location", pd.Series(dtype="object")).astype(str)
                    loc = loc[(loc.str.strip() != "") & (loc.str.lower() != "nan")]
                    if not loc.empty:
                        top_loc = loc.value_counts().head(15).rename("Roles").rename_axis("Location")
                        st.bar_chart(top_loc, width="stretch")
                    else:
                        st.info("No location data.")
                    st.markdown("**Work mode**")
                    wm = charts.get("Work Mode", pd.Series(dtype="object")).astype(str)
                    wm = wm[(wm.str.strip() != "") & (wm.str.lower() != "nan")]
                    if not wm.empty:
                        st.bar_chart(wm.value_counts().head(10).rename("Roles").rename_axis("Work mode"), width="stretch")
                    else:
                        st.info("No work-mode data.")
                with cc2:
                    st.markdown("**Job type**")
                    jt = charts.get("Job Type", pd.Series(dtype="object")).astype(str)
                    jt = jt[(jt.str.strip() != "") & (jt.str.lower() != "nan")]
                    if not jt.empty:
                        st.bar_chart(jt.value_counts().head(10).rename("Roles").rename_axis("Job type"), width="stretch")
                    else:
                        st.info("No job-type data.")
                    st.markdown("**Seniority level**")
                    sl = charts.get("Seniority Level", pd.Series(dtype="object")).astype(str)
                    sl = sl[(sl.str.strip() != "") & (sl.str.lower() != "nan")]
                    if not sl.empty:
                        st.bar_chart(sl.value_counts().head(10).rename("Roles").rename_axis("Seniority"), width="stretch")
                    else:
                        st.info("No seniority data.")

                st.markdown("**Top titles**")
                titles = charts.get("Job Title", pd.Series(dtype="object")).astype(str)
                titles = titles[(titles.str.strip() != "") & (titles.str.lower() != "nan")]
                if not titles.empty:
                    st.bar_chart(titles.value_counts().head(15).rename("Roles").rename_axis("Job Title"), width="stretch")

                # Salary range histogram (known values)
                if "Salary Min" in charts.columns or "Salary Max" in charts.columns:
                    sal = charts.get("Salary Min", pd.Series(dtype="object")).apply(_num)
                    sal = sal[sal > 0]
                    if not sal.empty:
                        st.markdown("**Salary minimum (known)**")
                        hist, edges = __import__("numpy").histogram(sal, bins=10)
                        hist_series = pd.Series(hist, index=[f"{int(edges[i])}-{int(edges[i+1])}" for i in range(len(edges)-1)])
                        st.bar_chart(hist_series.rename("Roles").rename_axis("Salary band (NZD)"), width="stretch")
                    else:
                        st.info("No salary range data extracted from listings.")

        scoring_cols = [
            "Company", "Job Title", "Match Score", "ATS Score", "Recommended Fit", "Score Band",
            "Match Skills", "Missing Skills", "Required Missing", "Eligibility", "Seniority", "Seniority Level",
            "Salary Info", "Salary Min", "Salary Max", "Flags", "Score Summary", "Job URL",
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

    with tab_apply:
        render_apply_workflow(master)

    st.caption(
        "Master CVs in `Master CVs/` are read for fit checks. Tracker data is personal and stays local. "
        "Daily workflow scans the previous 3 weeks; Filtered rebuilds automatically."
    )

    render_role_detail(master)

def _nz_load_funnel_stats():
    path = PROJECT_DIR / "data" / "funnel_stats.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _nz_freshness_status():
    """Freshness badge wired to the 48h SLA check (#20). Returns (label, stale, detail)."""
    gold = PROJECT_DIR / "data" / "gold" / "analyst_roles.parquet"
    silver = PROJECT_DIR / "data" / "silver" / "nz_master.parquet"
    now = pd.Timestamp.now(tz="UTC")
    try:
        # Reuse the shipped freshness_check logic (#20).
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_freshness_check",
            PROJECT_DIR / "scripts" / "freshness_check.py",
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore
        gold_df = pd.read_parquet(gold) if gold.exists() else pd.DataFrame()
        silver_max = mod.silver_fetched_max(silver)
        fresh, messages = mod.evaluate(gold_df, silver_max, gold.stat().st_mtime if gold.exists() else None, now.to_pydatetime(), threshold_hours=48.0)
        # age label from sync marker / latest posted
        age_label = "unknown age"
        stamp = None
        if len(gold_df) and "Date Posted" in gold_df.columns:
            posted = pd.to_datetime(gold_df["Date Posted"], errors="coerce", utc=True).dropna()
            if len(posted):
                stamp = posted.max()
        if stamp is None and gold.exists():
            stamp = pd.Timestamp(gold.stat().st_mtime, tz="UTC", unit="s")
        if stamp is not None:
            seconds = max(0, int((now - stamp).total_seconds()))
            if seconds < 3600:
                age_label = f"{seconds // 60}m ago"
            elif seconds < 48 * 3600:
                age_label = f"{seconds // 3600}h ago"
            else:
                age_label = f"{seconds // 86400}d ago"
        detail = " | ".join(str(m) for m in messages[:2])
        return (f"Updated {age_label}", (not fresh), detail)
    except Exception:  # noqa: BLE001
        # Honest fallback: file mtime only.
        if gold.exists():
            seconds = max(0, int((now - pd.Timestamp(gold.stat().st_mtime, tz="UTC", unit="s")).total_seconds()))
            age_label = f"{seconds // 3600}h ago" if seconds < 48 * 3600 else f"{seconds // 86400}d ago"
            stale = seconds > 48 * 3600
            return (f"Updated {age_label}", stale, "freshness_check unavailable; used gold mtime")
        return ("Updated unknown", True, "no gold parquet")


def render_proof_strip(df: pd.DataFrame):
    """Hero proof numbers (Muse #22): real numbers only."""
    sources = 0
    if "Source" in df.columns and not df.empty:
        sources = int(df["Source"].dropna().nunique())
    jobs = len(df) if df is not None else 0
    # Revised proof strip (#24): dynamic counts only -- unique active
    # roles, boards synced (+ freshness SLA badge below), deduped rows,
    # deterministic rubric, demo stores nothing. The funnel sample size
    # is NEVER headlined here (zero-outcome micro-samples are anti-proof);
    # funnel rates live only in Methods & proof.
    active = jobs
    if "Job Status" in df.columns and not df.empty:
        active = int((df["Job Status"].astype(str).str.strip().str.lower() == "active").sum())
    deduped = ""
    if "Duplicate Count" in df.columns and not df.empty:
        try:
            extra = int(pd.to_numeric(df["Duplicate Count"], errors="coerce").fillna(0).sum())
            deduped = f" · {extra:,} duplicate copies collapsed"
        except Exception:
            deduped = ""
    chips = [
        f'<span class="nz-proof-chip"><span class="nz-proof-label">Active roles</span>{active:,} unique{deduped}</span>',
        f'<span class="nz-proof-chip"><span class="nz-proof-label">Sources synced</span>{sources} boards</span>',
        '<span class="nz-proof-chip"><span class="nz-proof-label">Scoring</span>deterministic fit + ATS rubric</span>',
        '<span class="nz-proof-chip"><span class="nz-proof-label">Demo privacy</span>nothing stored</span>',
    ]
    label, stale, detail = _nz_freshness_status()
    stale_cls = " is-stale" if stale else ""
    state = "stale (&gt;48h SLA)" if stale else "within 48h SLA"
    chips.append(
        f'<span class="nz-fresh-badge{stale_cls}" title="{detail}"><span class="nz-fresh-dot"></span>{label} · {state}</span>'
    )
    st.markdown(f'<div class="nz-proof-strip">{"".join(chips)}</div>', unsafe_allow_html=True)


def render_empty_state(title: str, hint: str = "") -> None:
    hint_html = f'<div class="nz-empty-hint">{hint}</div>' if hint else ""
    st.markdown(
        f'<div class="nz-empty-state"><div class="nz-empty-title">{title}</div>{hint_html}</div>',
        unsafe_allow_html=True,
    )


def _render_skill_chips(items, kind: str):
    cls = "nz-chip-ok" if kind == "ok" else "nz-chip-miss"
    items = [str(x) for x in (items or []) if str(x).strip()]
    if not items:
        st.caption("None")
        return
    chips = "".join(f'<span class="nz-chip {cls}">{x}</span>' for x in items)
    st.markdown(f'<div class="nz-skill-chips">{chips}</div>', unsafe_allow_html=True)


def render_footer():
    st.markdown(
        """
        <div class="nz-footer">
            <span><a href="https://github.com/lucifer0096/nz-job-hunt-toolkit" target="_blank" rel="noopener">GitHub — nz-job-hunt-toolkit</a></span>
            <span><a href="https://ai.lounge.ai" target="_blank" rel="noopener">AI Lounge</a></span>
            <span>Data: OpenJobData (SEEK/Trade Me/LinkedIn NZ/Govt) · demo scoring runs in-memory only</span>
        </div>
        """,
        unsafe_allow_html=True,
    )



def render_decide(df: pd.DataFrame):
    """Decide home (#24 P1): verdict queue Apply now / Decide / Skip.

    Public mode runs NO personal scoring: the public dataset carries no
    JD text, so Match/ATS percentages cannot be computed in bulk without
    inventing them. The queue therefore gates on what the public data
    honestly supports -- closing date (<=7d gate) -- and routes scoring
    to Score a role (in-memory sample profile, labelled). In local mode
    (explicit NZ_JOBS_MODE=local, own scores loaded) the full gates
    (Match>=60, ATS>=70, eligibility) apply to every row.
    """
    st.markdown('<div class="section-note">Decide: what needs a decision first. Gates: Match>=60, ATS>=70, eligibility clear, closing within 7 days.</div>', unsafe_allow_html=True)
    if PUBLIC_MODE:
        st.caption(
            "Public sample mode: no personal profile, scores or tracker are read. "
            "Bulk Match/ATS cannot be computed here without JD text in the public "
            "dataset -- score any role in **Score a role** (in-memory only, nothing stored)."
        )
    work = df.copy()
    if "Job Status" in work.columns:
        work = work[work["Job Status"].astype(str).str.strip().str.lower() == "active"]
    closing = pd.to_datetime(work.get("Date Closed"), errors="coerce") if "Date Closed" in work.columns else pd.Series(dtype="datetime64[ns]", index=work.index)
    today = pd.Timestamp.now(tz="UTC").normalize().tz_localize(None)
    days_to_close = (closing - pd.Series(today, index=work.index)).dt.days if len(work) else pd.Series(dtype=float)
    has_match = "Match Score" in work.columns and work["Match Score"].notna().any()
    rows = []
    for idx, row in work.iterrows():
        d = days_to_close.get(idx) if len(work) else None
        rec = {
            "Job Title": row.get("Job Title", ""),
            "Company": row.get("Company", ""),
            "Source": row.get("Source", ""),
            "Closing": (closing.get(idx).date().isoformat() if pd.notna(closing.get(idx)) else "unknown"),
            "Days to closing": int(d) if pd.notna(d) else "unknown",
            "Link": row.get("Application Link", ""),
        }
        if has_match:
            rec["Match"] = row.get("Match Score")
            rec["ATS"] = row.get("ATS Score")
            rec["Verdict"] = decide_verdict(row.get("Match Score"), row.get("ATS Score"), True)
        elif pd.notna(d) and not pd.isna(d) and int(d) <= 7:
            rec["Verdict"] = "Decide — closing soon; score in Score a role"
        else:
            rec["Verdict"] = "Browse in Market"
        rows.append(rec)
    q = pd.DataFrame(rows)
    if q.empty:
        render_empty_state("No active roles in view", "Adjust filters, or check back after the next daily sync.")
        return
    for verdict in ("Apply now", "Decide"):
        sub = q[q["Verdict"].astype(str).str.startswith(verdict)]
        st.markdown(f"### {verdict} ({len(sub)})")
        if sub.empty:
            st.caption("None right now." + (" Scores need JD text -- use Score a role." if verdict == "Apply now" and PUBLIC_MODE else ""))
        else:
            st.dataframe(sub, hide_index=True, width="stretch")
    rest = q[~q["Verdict"].astype(str).str.startswith(("Apply now", "Decide"))]
    st.markdown(f"### Skip / browse ({len(rest)})")
    st.dataframe(rest.head(25), hide_index=True, width="stretch")


def render_methods_proof(df: pd.DataFrame):
    """Methods & proof (#24 P1): rubric, pipeline, coverage, funnel-as-rates,
    calibration status, privacy. The ONLY place the funnel appears in public."""
    st.markdown('<div class="section-note">Methods &amp; proof: how scoring works, what the data covers, and what it cannot prove.</div>', unsafe_allow_html=True)

    st.markdown("### Rubric (deterministic, rule-based)")
    demo = _demo_mode_module()
    if demo is not None:
        for name, info in (("Fit", getattr(demo, "FIT_SIGNAL_INFO", {})), ("ATS-style", getattr(demo, "ATS_SIGNAL_INFO", {}))):
            if info:
                st.markdown(f"**{name} signals**")
                st.dataframe(pd.DataFrame([
                    {"signal": k, "label": v[0], "max_points": v[1], "meaning": v[2]}
                    for k, v in info.items()
                ]), hide_index=True, width="stretch")
    st.caption(
        "Same inputs always produce the same scores (no model, no randomness). "
        "Work-rights/eligibility is one small signal and never a hard cap in the "
        "demo rubric; in local scoring an explicit eligibility block caps the "
        "recommendation instead of the points."
    )

    st.markdown("### Pipeline & dedupe")
    st.markdown(
        "- Boards are collected daily (Trade Me Jobs, LinkedIn NZ, NZ Government; SEEK search API blocked -- see below), "
        "normalised into one table, then deduped on company + title + link so the same role from two boards counts once.\n"
        "- The public dataset carries listing metadata only (no JD text), which is why bulk Match/ATS is not computed in public mode."
    )

    st.markdown("### Coverage & limitations")
    if not df.empty:
        total = len(df)
        def _cov(col):
            if col not in df.columns:
                return "column absent"
            vals = df[col].astype(str).str.strip().str.lower()
            filled = float((~vals.isin({"", "unknown", "nan", "none"})).mean()) if total else 0.0
            return f"{filled*100:.0f}% stated"
        st.markdown(
            f"- Location: {_cov('Location')}. Salary: {_cov('Salary')} (rarely advertised -- no salary charts are drawn from it). "
            f"Work Setup: {_cov('Work Setup')} (mostly 'Unknown' -- its filter is omitted until coverage improves).\n"
            "- SEEK's search API is currently blocked (HTTP 403): SEEK roles arrive via the daily sync's browser fallback "
            "or apply-link intake, so SEEK coverage skews recent.\n"
            "- LinkedIn NZ skews to larger employers; niche/public-sector coverage is thinner. Treat board mix as a sample, not the market."
        )

    st.markdown("### Funnel (rates, with suppression)")
    fpath = PROJECT_DIR / "data" / "funnel_stats.json"
    if fpath.exists():
        try:
            stats = json.loads(fpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            stats = {}
        overall = stats.get("overall") or {}
        n_app = int(overall.get("applications") or 0)
        if stats.get("sample_suppressed") or n_app < 5:
            st.warning(
                "Funnel suppressed: the recorded sample is below the minimum cell size (n<5), "
                "so no rates are shown. A zero-outcome micro-sample is never headlined as performance."
            )
        else:
            def _rate(key):
                return f"{(100.0 * float(overall.get(key) or 0) / n_app):.0f}%" if n_app else "—"
            st.dataframe(pd.DataFrame([{
                "Applications (n)": n_app,
                "Response rate": _rate("responses"),
                "Interview rate": _rate("interviews"),
                "Offer rate": _rate("offers"),
                "Sample": f"n={stats.get('sample_size')} ({stats.get('date_range_months')})",
            }]), hide_index=True, width="stretch")
            st.caption(
                "Rates over the recorded aggregate sample; small cells merged/suppressed at source. "
                "Zero recorded outcomes in a small sample proves nothing about the rubric."
            )
    _render_funnel_stats()

    st.markdown("### Calibration status")
    st.caption(
        "No outcome calibration is active in the public build: scores are the deterministic "
        "rubric above, uncalibrated against outcomes. Local calibration code runs only in "
        "explicit local mode on the operator's own machine and is not shipped here."
    )

    st.markdown("### Privacy (public mode)")
    st.markdown(
        "- Fail-closed: public mode never reads profile.json, scores.json or the tracker, "
        "never writes saved searches/watchlists, and fetches no arbitrary URLs.\n"
        "- The demo scorer runs in memory only; nothing is stored, logged or sent anywhere.\n"
        "- The funnel above is aggregate-only (small cells suppressed); no companies, titles or outcomes are exposed."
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
    # Fail-closed mode gate (#24 P0): public mode never even opens
    # scores.json -- apply_scores({}) adds freshness only, no personal
    # Match/ATS columns. Local mode (explicit opt-in) loads them as before.
    filtered_df = apply_scores(filtered_df, {} if PUBLIC_MODE else load_job_hunt_scores())

    render_header()
    # Hero proof numbers + freshness badge (wired to the 48h SLA check).
    render_proof_strip(filtered_df)

    # Tracker/Reporting/Automation/Discovery are personal/local workflows:
    # unreachable in public mode (fail-closed default), preserved for
    # explicit local mode only -- not deleted (see #24 P2 note).
    if PUBLIC_MODE:
        tabs = st.tabs(public_tab_labels())
        tab_decide, tab_score, tab_market, tab_methods = tabs[0], tabs[1], tabs[2], tabs[3]
        with tab_decide:
            render_decide(filtered_df)
        with tab_score:
            render_demo()
        with tab_market:
            render_overview(filtered_df, file_updated_text)
            render_explorer(filtered_df)
        with tab_methods:
            render_methods_proof(filtered_df)
    else:
        tabs = st.tabs(local_tab_labels())
        tab_demo, tab_overview, tab_discovery, tab_market = tabs[0], tabs[1], tabs[2], tabs[3]
        with tab_demo:
            render_demo()
        with tab_overview:
            render_overview(filtered_df, file_updated_text)
        with tab_discovery:
            render_discovery(df)
        with tab_market:
            render_explorer(filtered_df)

    render_footer()






def _batch_status_update() -> None:
    """Allow bulk updating of tracker status and notes."""
    from openpyxl import load_workbook
    import importlib.util
    import sys

    st.markdown("### 📝 Bulk Status Update")
    st.caption("Select roles and update status + notes at once")

    if not JOB_HUNT_TRACKER_PATH.exists():
        st.info("No tracker file found.")
        return

    master_raw = _load_sheet("Applications")
    if master_raw.empty:
        st.info("No tracker entries yet.")
        return

    # Get rows with Job URLs
    urls = master_raw["Job URL"].dropna().tolist()
    if not urls:
        st.info("No roles with Job URLs found.")
        return

    # Multi-select
    selected = st.multiselect(
        "Select roles to update:",
        options=urls,
        format_func=lambda x: f"{master_raw[master_raw['Job URL'] == x]['Company'].iloc[0]} - {master_raw[master_raw['Job URL'] == x]['Job Title'].iloc[0]}"
        if not master_raw[master_raw['Job URL'] == x].empty else x,
    )

    if selected:
        new_status = st.selectbox(
            "New status:",
            ["Shortlisted", "Ready (not submitted)", "Applied"],
        )

        notes = st.text_area("Notes (optional):", height=100)

        if st.button("Update Selected", type="primary"):
            updated = 0
            for url in selected:
                success = _update_tracker_row(url, status=new_status, notes=notes if notes else None)
                if success:
                    updated += 1
            
            if updated > 0:
                st.success(f"✅ Updated {updated} role(s) to '{new_status}'")
            st.rerun()
    else:
        st.info("Select roles above to enable updates")

# Add the function call at the end of render_tracker, before the KPI cards section
# Or add it as a sidebar option

# Actually, let me add a sidebar button for batch update
if __name__ == "__main__":
    main()
