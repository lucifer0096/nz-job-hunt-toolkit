# NZ Jobs Toolkit

[![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://nz-job-hunt-toolkit.streamlit.app)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![GitHub repo](https://img.shields.io/badge/repo-lucifer0096%2Fnz--job--hunt--toolkit-181717)](https://github.com/lucifer0096/nz-job-hunt-toolkit)

Automated NZ job hunt toolkit with live SEEK data, ATS scoring, and Streamlit dashboard.

**Repository:** [lucifer0096/nz-job-hunt-toolkit](https://github.com/lucifer0096/nz-job-hunt-toolkit)

**App:** [Open local app](http://localhost:8501) · [App source code](https://github.com/lucifer0096/nz-job-hunt-toolkit/tree/main/NZ-Jobs-Dashboard/app/app.py) · [Streamlit Cloud deploy](https://share.streamlit.io) · **Cloud URL:** `https://nz-job-hunt-toolkit.streamlit.app` (once deployed)

This toolkit automates the process of fetching, scoring, and tracking data analyst and BI roles from New Zealand job portals. It consists of:

- **Live SEEK data** fetched and refreshed daily via GitHub Actions
- **ATS-style fit scoring** against your profile (target titles, salary, skills, seniority)
- **Streamlit dashboard** — a merged "Job Market + Applications" tab view
- **Excel tracker** — your personal application ledger with Match/ATS scores and Fit recommendations
- **Daily workflow** — 4× daily automatic runs (every 6 hours, timed for Auckland NZDT)

## 📊 Workflow Automation Flowchart

```mermaid
flowchart TD
    subgraph "GitHub Actions Scheduler"
        A1[ cron: 0 5 * * * ] -->|5am UTC| A2[6pm NZDT]
        A3[ cron: 0 11 * * * ] -->|11am UTC| A4[12am midnight NZDT]
        A5[ cron: 0 17 * * * ] -->|17pm UTC| A6[6am NZDT]
        A7[ cron: 0 23 * * * ] -->|23pm UTC| A8[12pm noon NZDT]
    end

    subgraph "Daily Job Hunt Pipeline"
        B1[Start: workflow_dispatch or scheduled trigger] --> B2[Check profile.json]
        B2 -- No --> B3[Exit 0: Graceful skip]
        B2 -- Yes --> B4[Install dependencies]
        B4 --> B5[Fetch jobs from SEEK, Trade Me, LinkedIn, Govt]
        B5 --> B6[Filter: scan previous 3 weeks]
        B6 --> B7[Score against profile.json]
        B7 --> B8[Update scores.json with fit/ats/band]
        B8 --> B9[Update tracker Excel]
    end

    subgraph "Tracker Tabs (applications.xlsx)"
        B9 --> T1[Tab 1: Applications - master list with all scored roles from last 3 weeks]
        B9 --> T2[Tab 2: Filtered - next tab with only roles matching ATS >= 70 and Fit >= 60]
        T1 --> T3[Summary, Submitted, Needs User Input, Ready, Skipped, Interviews & Outcomes groups]
    end

    subgraph "Final Steps"
        T1 --> B10[Upload applications.xlsx as artifact]
        T2 --> B10
        B10 --> B11[Always exit 0: Workflow never fails]
    end

    style B1 fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    style B3 fill:#fff3e0,stroke:#ef6c00,stroke-width:2px
    style B2 fill:#fff3e0,stroke:#ef6c00,stroke-width:2px
    style B6 fill:#e1f5fe,stroke:#01579b,stroke-width:2px
    style T1 fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
    style T2 fill:#ffeb3b,stroke:#f57f17,stroke-width:2px
    style B11 fill:#ffeb3b,stroke:#f57f17,stroke-width:2px
```

*The workflow runs **4× daily** at 6-hour intervals (UTC), converted for Auckland NZDT:*
- **6:00 PM NZDT** (5am UTC)
- **12:00 AM midnight NZDT** (11am UTC)
- **6:00 AM NZDT** (17pm UTC)
- **12:00 PM noon NZDT** (23pm UTC)

## Features

- ✅ Fetches jobs from SEEK, Trade Me, LinkedIn, and Govt Jobs portals
- ✅ Scans jobs posted in the **previous 3 weeks** (configurable with `--weeks-back`)
- ✅ Rules-based fit scoring (model-free, deterministic, reproducible)
- ✅ **Master list** on Applications tab with all scored roles from last 3 weeks
- ✅ **Filtered** tab (next tab) with only roles matching **ATS >= 70** and **Fit >= 60**
- ✅ Auto-populated tracker Excel with Match Score, ATS Score, and Fit recommendations
- ✅ Daily GitHub Actions workflow (4× daily, guaranteed exit 0)
- ✅ Profile-driven scoring (11 target titles, $80–100k NZD, 5 years experience, 17 skills)
- ✅ Dark themed Streamlit dashboard with KPI cards, freshness pill, and horizontal bar charts
- ✅ All four NZ job portals covered (SEEK primary, Trade Me/LinkedIn/Govt via browser adapters)
- ✅ Source tagging on all job data (seek, linkedin, trademe, govt)

## App

**Run locally:**
```bash
git clone https://github.com/lucifer0096/nz-job-hunt-toolkit.git
cd nz-job-hunt-toolkit

# Install dependencies
pip install -r NZ-Jobs-Dashboard/requirements.txt
pip install -r NZ-Jobs-Dashboard/requirements-jobhunt.txt

# Launch the Streamlit dashboard
streamlit run NZ-Jobs-Dashboard/app/app.py
```

**Open in browser:** http://localhost:8501

**App source code:** [`NZ-Jobs-Dashboard/app/app.py`](NZ-Jobs-Dashboard/app/app.py)

**Deploy online (Streamlit Community Cloud):**
1. Go to https://share.streamlit.io
2. Connect GitHub repo `lucifer0096/nz-job-hunt-toolkit`
3. **Main file path:** `NZ-Jobs-Dashboard/app/app.py`
4. Deploy → app will be live at `https://nz-job-hunt-toolkit.streamlit.app`

## Quick Start

```bash
# Clone the repo
git clone https://github.com/lucifer0096/nz-job-hunt-toolkit.git

# Run daily sync + score + tracker update
python3 daily_job_hunt.py --limit 9999 --min-fit 60 --weeks-back 3

# Launch the Streamlit dashboard
streamlit run NZ-Jobs-Dashboard/app/app.py
```

## Workflow

The GitHub Actions workflow runs **4× daily** at 6-hour intervals (UTC), converted for Auckland NZDT:
- 6:00 PM NZDT, 12:00 AM NZDT, 6:00 AM NZDT, 12:00 PM NZDT

Each run:
1. Syncs job data from all four boards
2. Filters to jobs posted in the **previous 3 weeks**
3. Scores jobs against your profile
4. Updates `scores.json` with fit/ats/band data
5. Updates the tracker Excel:
   - **Applications** tab (master): every scored role from last 3 weeks
   - **Filtered** tab (next tab): roles matching **ATS >= 70** and **Fit >= 60**
6. Uploads artefact — always exits 0

**Tracker structure:** `applications.xlsx` with sheets Summary, Applications, Filtered, Submitted, Needs User Input, Ready (Not Submitted), Skipped, Interviews & Outcomes.

**Run manually:** `python3 daily_job_hunt.py --limit 9999 --min-fit 60 --weeks-back 3`

## Data Sources

- **Primary:** [SEEK NZ](https://www.seek.co.nz) — live API integration
- **Browser-rendered:** Trade Me (JS-gated), LinkedIn (Playwright), Govt Jobs (AJAX)
- **Fallback:** OpenJobData mirror (staleness guard >3 days)

## Profile

Your job preferences are stored in `nz-job-hunt/profile.json`:
- 11 target titles (Data Analyst, Business Intelligence Analyst, etc.)
- Salary: $80–100k NZD
- 5 years experience, senior seniority
- 17 skills (SQL, Python, R, Tableau, Power BI, Excel, Git, etc.)

## License

MIT