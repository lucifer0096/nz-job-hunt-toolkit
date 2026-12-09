# NZ Jobs Toolkit

Automated NZ job hunt toolkit with live SEEK data, ATS scoring, and Streamlit dashboard.

**Repository:** [lucifer0096/nz-job-hunt-toolkit](https://github.com/lucifer0096/nz-job-hunt-toolkit)

This toolkit automates the process of fetching, scoring, and tracking data analyst and BI roles from New Zealand job portals. It consists of:

- **Live SEEK data** fetched and refreshed daily via GitHub Actions
- **ATS-style fit scoring** against your profile (target titles, salary, skills, seniority)
- **Streamlit dashboard** — a merged "Job Market + Applications" tab view
- **Excel tracker** — your personal application ledger with Match/ATS scores and Fit recommendations
- **Daily workflow** — 4× daily automatic runs (every 6 hours, timed for Auckland NZDT)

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
