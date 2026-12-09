# NZ Jobs Toolkit

Automated NZ job hunt toolkit with live SEEK data, ATS scoring, and Streamlit dashboard.

**Repository:** [lucifer0096/nz-job-hunt-toolkit](https://github.com/lucifer0096/nz-job-hunt-toolkit)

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
        A2 --> B1[Start: workflow_dispatch or scheduled trigger]
        B1 --> B2[Check profile.json exists]
        B2 -- No --> B3[Exit 0: Graceful skip]
        B2 -- Yes --> B4[Install dependencies]
        B4 --> B5[Fetch jobs from SEEK, Trade Me, LinkedIn, Govt]
        B5 --> B6[Score jobs against profile.json]
        B6 --> B7[Update tracker Excel (applications.xlsx)]
        B7 --> B8[Update scores.json with fit/ats/band]
        B8 --> B9[Upload applications.xlsx as artifact]
        B9 --> B10[Always exit 0: Workflow never fails]
    end

    style A1 fill:#e1f5fe,stroke:#01579b,stroke-width:2px
    style B1 fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    style B3 fill:#fff3e0,stroke:#ef6c00,stroke-width:2px
    style B2 fill:#fff3e0,stroke:#ef6c00,stroke-width:2px
    style B10 fill:#ffeb3b,stroke:#f57f17,stroke-width:2px
```

*The workflow runs **4× daily** at 6-hour intervals (UTC), converted for Auckland NZDT:*
- **6:00 PM NZDT** (5am UTC)
- **12:00 AM midnight NZDT** (11am UTC)
- **6:00 AM NZDT** (17pm UTC)
- **12:00 PM noon NZDT** (23pm UTC)

## Features

- ✅ Fetches jobs from SEEK, Trade Me, LinkedIn, and Govt Jobs portals
- ✅ Rules-based fit scoring (model-free, deterministic, reproducible)
- ✅ Auto-populated tracker Excel with Match Score, ATS Score, and Fit recommendations
- ✅ Daily GitHub Actions workflow (4× daily, guaranteed exit 0)
- ✅ Profile-driven scoring (11 target titles, $80–100k NZD, 5 years experience, 17 skills)
- ✅ Dark themed Streamlit dashboard with KPI cards, freshness pill, and horizontal bar charts
- ✅ All four NZ job portals covered (SEEK primary, Trade Me/LinkedIn/Govt via browser adapters)
- ✅ Source tagging on all job data (seek, linkedin, trademe, govt)

## Quick Start

```bash
# Clone the repo
git clone https://github.com/lucifer0096/nz-job-hunt-toolkit.git

# Run daily sync + score + tracker update
python3 scripts/daily_job_hunt.py --limit 5 --min-fit 60

# Launch the Streamlit dashboard
streamlit run app/app.py
```

## Workflow

The GitHub Actions workflow runs **4× daily** at 6-hour intervals (UTC), converted for Auckland NZDT:
- 6:00 PM NZDT, 12:00 AM NZDT, 6:00 AM NZDT, 12:00 PM NZDT

Each run:
1. Syncs job data from all four boards
2. Scores jobs against your profile
3. Updates the tracker Excel
4. Updates `scores.json` with fit/ats/band data
5. Uploads artefact — always exits 0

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