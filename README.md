# NZ Jobs Toolkit

[![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://nz-jobs-dashboard.streamlit.app)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![GitHub repo](https://img.shields.io/badge/repo-lucifer0096%2Fnz--job--hunt--toolkit-181717)](https://github.com/lucifer0096/nz-job-hunt-toolkit)

Automated NZ job hunt toolkit with multi-board NZ job data (SEEK search API currently blocked — see Sources), profile-driven matching, ATS scoring, an Excel tracker, a Streamlit dashboard, automation, reporting, and quality checks.

**Repository:** [lucifer0096/nz-job-hunt-toolkit](https://github.com/lucifer0096/nz-job-hunt-toolkit)

**App:** [Open local app](http://localhost:8501) · [App source code](https://github.com/lucifer0096/nz-job-hunt-toolkit/tree/main/NZ-Jobs-Dashboard/app/app.py) · [Streamlit Cloud](https://share.streamlit.io) · **Cloud URL:** `https://nz-jobs-dashboard.streamlit.app`

## What it does

Fetches data-analytics, business-analytics, insights, reporting, BI, application-specialist, implementation, systems, and related roles across New Zealand. Scans jobs posted in the **previous 3 weeks** (configurable `--weeks-back`) across Trade Me Jobs, LinkedIn NZ and NZ Government (SEEK's search API is currently blocked — see Discovery), plus **apply-link** intake for any listing. Scores roles against `profile.json` + your **Master CVs** with match score, ATS score, recommended fit, match/missing skills, seniority, salary, eligibility, location, work mode, company, dates, company size, scoring evidence, flags. Maintains `applications.xlsx` master + filtered + group sheets. Renders a multi-tab dashboard. Runs scheduled automation + digests + calendar + checks. No invented claims, salary, company size, dates, sources, results, or experience.

## Architecture

```mermaid
flowchart LR
    TM["Trade Me<br/>headless browser"]
    LI["LinkedIn NZ<br/>headless browser"]
    GOV["NZ Govt Jobs<br/>headless browser"]
    SEEK["SEEK NZ<br/>search API (blocked, HTTP 403)"]
    AL["Apply-link intake<br/>URL / JD paste"]
    SYNC["sync_nz_jobs.py<br/>fetch, silver master"]
    GOLD["gold parquet<br/>analyst_roles, deduped at ingest"]
    JD["fetch_jd.py<br/>JD text store"]
    SCORE["score.py + tracker.py<br/>Match + ATS scoring"]
    APP["Streamlit dashboard (public)<br/>Decide · Score a role · Market · Methods &amp; proof"]
    XLSX["applications.xlsx<br/>tracker (local only, never committed)"]
    TM --> SYNC
    LI --> SYNC
    GOV --> SYNC
    SEEK -.-> SYNC
    AL --> SCORE
    SYNC --> GOLD
    SYNC --> JD
    JD --> SCORE
    GOLD --> APP
    SCORE --> APP
    SCORE --> XLSX
```

![Dashboard Overview](docs/assets/dashboard-overview.png)

*Real capture of the public deployment view (29 Dec 2026): Overview tab, KPIs,
jobs-by-group and the honest work-setup disclosure note. The personal
Tracker/Reporting/Automation tabs are not shown on the public deployment.*

**Mobile:** at phone widths the filter sidebar overlays (capped at 78vw) and
collapses via its « control; tab labels and KPIs remain untruncated with no
horizontal scrolling (verified at 400px width). Capture:
`docs/assets/dashboard-mobile.png`.

**Cold start (local machine, 29 Dec 2026):** `import app` 0.73s,
`load_data` on the gold parquet 0.05s, full `render_check.py` 2.6s wall —
measured before any optimisation; no optimisation was needed.

## App tabs

1. **Overview** - KPIs, jobs by group/work/status/source, postings, freshness, about
2. **Score a role** - zero-login: paste a JD + CV (sample-data button included), verdict-first (Match>=60 / ATS>=70 / eligibility gates), fit + ATS rubric breakdown with signal explanations, matched/missing + required-missing skills, eligibility, flags, posting flags, neutral-assumption disclosure. In-memory only; no personal profile/tracker data in this path
3. **Market** - merged overview + explorer: KPIs, coverage-laelled charts (blank-field charts omitted), full filtered job table; sidebar filters only on fields with coverage. No empty Match/ATS columns in public mode
4. **Methods & proof** - rubric weights/bands, pipeline + dedupe, coverage/limitations (SEEK blocked, LinkedIn skew), funnel as rates with n + suppression + zero-outcome caveat, calibration status, privacy

Public mode is fail-closed (default): it never reads `profile.json`/`scores.json`/tracker, never writes saved searches/watchlists, and fetches no arbitrary URLs. The Discovery apply-link workflow (URL fetch) and tracker scoring are reachable only with explicit `NZ_JOBS_MODE=local` on the operator's own machine; that code is preserved for local mode, not deleted.
5. **Tracker** *(local-only, hidden on the public deployment)*
   - **Filtered matching** - match >= 60 + ATS >= 70, best-first
   - **Master list** - all scored roles from last 3 weeks
   - **Company insights** - name + repeat + hiring + size + rating + matching + work + salary + location + honest missing
   - **Scoring details** - match + ATS + recommended + score + match/missing + required + evidence + section breakdown + eligibility + clearance + licence + visa + sponsorship + seniority + salary + rewards + title + role family + semantic status + flags + recommendations + clustering + skills matrix + upskilling + calibration + rubric + trends + charts
   - **Dates & closing** - Date Posted + Date Closing + days since posted + days until close + closing soon + `.ics` + reminders
   - **Applications workflow** - Kanban + per-stage counts + move + notes + attachments + reminders + interviews + outcomes + conversion + packages + local inbox scan + suggested responses
   - **Role detail + apply workflow** - per-role score + evidence + flags + match/missing + honest gaps + **CV match + recommended master CV + tailored CV + cover letter + ATS keywords + interview prep + recruiter outreach + follow-up + versions + profile suggestions + checklist + apply/status/notes + mailto**
   - Filters: search + full-text JD + match + ATS + recommended + company size + location + source + work mode + type + seniority + salary + closing + posted + remote + matching; sort + pagination; CSV + `.ics` + Markdown + DOCX + PDF + calendar + email; honest missing
6. **Reporting** *(local-only)* - weekly + monthly digest; new matching; closing; pipeline; source + board; company + repeat + hiring velocity + size + NZ + work + salary + location; location + work + salary + seniority dashboards; title + skill + salary + location trends; keyword emergence; per-day + per-week + per-run history + diffs; downloads; honest insufficient
7. **Automation** *(local-only)* - digest preview + channels + dry-run + send (Slack / Teams / Discord / Telegram / email); digest; GitHub Actions + scheduled + dispatch + outputs + rendered + secrets names; n8n / Make / Zapier + payload + templates + webhook + local-first + CRM + calendar + Slack; calendar per-role + combined + follow-up + interview + response + closing + posted + inbound + `.ics`; mobile + PWA + responsive + print + lightweight; voice note honest; no secrets printed + no synthetic + no pressure
8. **Quality + Privacy** *(local-only)* - **96 pytest tests**; schema validation; rendering + filters; scoring + tracker rebuild; e2e screenshot; retry + backoff + rate + stale + source health + canary + rendered/API + screenshot; PII + secrets scan + masked; committed artifacts; verify `.gitignore`; no personal CVs committed verification; local-first; data retention + export + delete confirmation; `.env.example`; secrets in env + GitHub; **RUNBOOK.md**; pre-commit; branch protection; LFS guide; no remediation without explicit confirmation

## Tracker

`applications.xlsx` at `NZ-Jobs-Dashboard/nz-job-hunt/applications.xlsx`.

**Always kept in sync (both copies):** the repo copy above and the local E-drive copy you open in Excel (`E:\NZ-Jobs-Dashboard\nz-job-hunt\applications.xlsx`; WSL `/mnt/e/NZ-Jobs-Dashboard/nz-job-hunt/applications.xlsx`). Every tracker rebuild automatically mirrors the saved file (plus sibling `scores.json`) to the other canonical location when present, so the two copies stay identical. If you edit the Excel file by hand, save it, then copy/trigger a rebuild so the repo copy catches up — never leave the copies diverged.

**Private tracker repo (optional):** the tracker also syncs daily to a private GitHub repo (`nz-job-hunt-tracker`), mounted here as the `NZ-Jobs-Dashboard/nz-job-hunt/tracker-private/` submodule so the Ready list is readable without the operator's laptop. It is not needed for the public app: clone normally (without `--recurse-submodules`) and the submodule folder simply stays empty without access — that is expected, not a broken clone. The public app and CI never initialise it.

**Sheets:** Summary, Applications, Filtered, Submitted, Needs User Input, Ready (Not Submitted), Skipped, Interviews & Outcomes.

**Applications (master) columns:**

Date · Company · Job Title · Source · Job URL · Location · Work Mode · Match Score · Resume Used · Cover Letter · Status · Notes · ATS Score · **Date Posted** · **Date Closing** · **Freshness Score** · **Priority Score**

**Priority Score** (0–100): 60% Freshness Score + 40% Match Score, so freshness carries the highest weight and the newest roles rank first (unknown freshness = Priority equals Match). The Filtered sheet sorts by Freshness, then Match. Scores can be refreshed honestly at any time with `refresh_tracker_scores.py` (recomputes Match + ATS for every unscored-stale row with the current scorer; already-Applied rows keep their submitted scores).

**Freshness Score** (0–100, last column): how recently the role was posted — 100 if posted today, halving every 7 days (1 day ≈ 90.6, 2 days ≈ 82, 7 days = 50, 14 days = 25). Computed on every tracker rebuild from Date Posted when known, otherwise from the SEEK “Posted … ago” stamp in the captured JD relative to the date the role was added to the tracker. Blank when no posted date can be derived (never invented).

Filtered + group sheets are rebuilt from master. Filtered shows only matching roles (Match >= 60 + ATS >= 70) sorted best-first. Added render-time fields include Posting Date, End Date, days, job type, department, company size + rating, match skills + missing + required + evidence, eligibility, seniority, salary + range, rewards, score band + summary + flags, recommended fit.

**Matching criteria:** `Match Score >= 60`, `ATS Score >= 70`, title relevance, skills, seniority, location, salary, work-rights + clearance + eligibility, recency, company + honest gap. **No job limit** (`--limit 9999`; GitHub Actions `limit` default `9999`; `min-fit` `60`; `--min-fit`, `--weeks-back`, `--skip-sync`; `min_fit` + `weeks_back` in workflow dispatch). **ATS filtering + matching implemented.**

**Data coverage:** depends on what listings disclose + what is scraped; honestly **Not specified** / blank when unknown. No invented company, size, salary, dates, location, industry, website, rating, or results.

## Scanning + scoring

Sources (active / fallback / stub / blocked registered honestly): SEEK NZ (search API currently blocked — HTTP 403 verified Dec 2026; browser fallback in the local daily runner, apply-link intake); Trade Me Jobs; LinkedIn NZ; NZ Government; OpenJobData mirror fallback; Indeed blocked (apply-link); WowJobs / Jora / Hays / Robert Half / Randstad / SI News / company careers stubs. **Apply-link** intake scores any pasted or fetched job. Canonical matching keys normalize SEEK `/job/NNNN`, `nz.seek.com` vs `www.seek.co.nz`, query/fragment, trailing slash.

**Scoring rubric v1.0:** skills 40 · title 15 · seniority 15 · location 15 · salary 10 · rights 5; match/fit threshold 60; ATS + matching threshold 70; master CV + profile evidence; match/missing/required; required / preferred / nice-to-have sections; per-skill evidence; honest gaps; no fabricated keyword insertion; keyword presence cannot substitute verified experience. Master CVs in `NZ-Jobs-Dashboard/Master CVs/` (or `Master CVs/`, env `NZ_MASTER_CVS`) - **not committed**; supported `.docx` `.md` `.txt` `.html` `.pdf` (PDF needs `pypdf`); master variants (Data Analyst / Business Analyst / Application Specialist / Implementation Consultant); local Ollama optional.

**Profile** at `NZ-Jobs-Dashboard/nz-job-hunt/profile.json`; `profile.example.json` safe copy; target titles; skills; seniority; salary; experience; location; work rights; `profile` suggestions need explicit approval.

## Workflow

GitHub Actions `.github/workflows/`:

- **daily-job-hunt** - scheduled **4x daily** at 6-hour intervals + dispatch. Scheduled (UTC): `0 5`, `0 11`, `0 17`, `0 23` = Auckland NZDT **6pm / 12am / 6am / 12pm**. Steps: checkout; Python; deps + Playwright; profile; `daily_job_hunt.py --limit 9999 --min-fit 60 --weeks-back 3`; sync + fetch + score + tracker + Filtered; snapshot; artifact `applications-xlsx`; commit `applications.xlsx`, `scores.json`, `jds/`, `runs/`; failure alert. Conditional `profile.json`; never hides failure; always exits 0 only on graceful skip as coded (honest).
- **weekly-digest** - Monday + dispatch; period; Slack + Teams + Discord + Telegram + email if secrets; digest content; failure alert
- **run-checks** - compile + render + selftest; rendered check uses `NZ-Jobs-Dashboard/scripts/render_check.py`
- **screenshot-checks** - headless Chromium + screenshot + rendered content + artifact + failure; `screenshot_check.py`
- **run-app-check** - app check (existing)
- **sync-nz-jobs** - NZ job sync (existing)
- Failure alerts; no secrets in logs; standalone scripts replace heredoc; verified `Run Checks`, `Screenshot Checks`, `Weekly Digest` passed; `Daily Job Hunt Run` corrected

Scheduled pushes: matching + closing; digest; tracker + scores + JDs + runs committed. Generated workflow templates rendered in app.

## Workflow automation flowchart

```mermaid
flowchart TD
    subgraph Scheduler
        A1[cron 0 5 * * *] --> A2[6pm NZDT]
        A3[cron 0 11 * * *] --> A4[12am NZDT]
        A5[cron 0 17 * * *] --> A6[6am NZDT]
        A7[cron 0 23 * * *] --> A8[12pm NZDT]
    end

    subgraph DailyJobHunt
        B1[Scheduled or dispatch trigger] --> B2[Check profile.json]
        B2 -- No --> B3[Graceful skip]
        B2 -- Yes --> B4[Install dependencies + Playwright]
        B4 --> B5[Fetch from SEEK + Trade Me + LinkedIn + Govt + apply-link]
        B5 --> B6[Filter previous 3 weeks]
        B6 --> B7[Score against profile + master CVs]
        B7 --> B8[Update scores.json + components + evidence + sections]
        B8 --> B9[Update applications.xlsx master]
    end

    subgraph TrackerTabs
        B9 --> T1[Applications master list]
        B9 --> T2[Filtered matching Match >= 60 ATS >= 70]
        B9 --> T3[Company + Scoring + Dates + Applications workflow + Role detail + CV + apply]
        B9 --> T4[Group sheets + Summary]
    end

    subgraph Reporting
        B9 --> R1[Digest + source + company + location + salary + seniority + trends + run history]
    end

    subgraph Automation
        B9 --> X1[Notifications + calendar + n8n + Make + Zapier + GitHub Actions + mobile]
    end

    subgraph Quality
        B9 --> Q1[Tests + schema + scraper + privacy + PII + runbook + LFS + branch hygiene]
    end

    B9 --> B10[Artifact + snapshot]
    B9 --> B11[Commit tracker + scores + JDs + runs]
    B10 --> B12[Render checks + screenshot checks + failure alerts + weekly digest]
```

## Run locally

```bash
git clone https://github.com/lucifer0096/nz-job-hunt-toolkit.git
cd nz-job-hunt-toolkit

python3 -m venv .venv
source .venv/bin/activate    # Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -r NZ-Jobs-Dashboard/requirements.txt
pip install -r NZ-Jobs-Dashboard/requirements-jobhunt.txt
python -m playwright install chromium   # for rendered sources + PDF + screenshots

# Full scan + score + tracker update
python3 daily_job_hunt.py --limit 9999 --min-fit 60 --weeks-back 3

# Launch app
streamlit run NZ-Jobs-Dashboard/app/app.py
```

Open http://localhost:8501. `streamlit cache clear` if stale. Copy `.env.example` to `.env`; never commit real secrets. Voice + CVs private. Copy `NZ-Jobs-Dashboard/nz-job-hunt/profile.example.json` to `profile.json`. Add private `Master CVs/`.

**Corrected commands:** `python3 daily_job_hunt.py` (repo root; auto-detects `NZ-Jobs-Dashboard`); NOT `python3 scripts/daily_job_hunt.py`. `streamlit run NZ-Jobs-Dashboard/app/app.py`; NOT `streamlit run app.py` from repo root.

## Scripts + modules

`.opencode/skills/nz-job-hunt/scripts/` - `score.py`, `tracker.py`, `fetch_jd.py`, `matching.py`, `discovery.py`, `cv_prep.py`, `apply_workflow.py`, `reporting.py`, `automation.py`, `quality_privacy.py`, `common.py`, `ats_score.py`, `selftest.py`; `NZ-Jobs-Dashboard/scripts/` - `daily_job_hunt.py`, `sync_nz_jobs.py`, `browser_sources.py`, `job_taxonomy.py`, `render_check.py`, `save_run_snapshot.py`, `weekly_digest.py`, `screenshot_check.py`; app `NZ-Jobs-Dashboard/app/app.py`.

## Tests + checks

```bash
pip install -r NZ-Jobs-Dashboard/requirements.txt -r NZ-Jobs-Dashboard/requirements-jobhunt.txt
python -m pytest -q   # 116 tests, hermetic: no personal profile.json needed
python3 NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts/selftest.py
python3 NZ-Jobs-Dashboard/scripts/render_check.py
```

**116 tests pass** (also run in CI by the Run Checks workflow). Unit + integration + rendering + filters + scoring + tracker rebuild + discovery + CV + apply + reporting + automation + quality; test fixtures separate from personal data. Schema + PII + secret + runbook checks. Screenshot e2e (`docs/assets/nz-decide-home.png`, `docs/assets/nz-score-verdict.png`, `docs/assets/nz-methods-proof.png`).

## Deploy online (Streamlit Community Cloud)

1. This repo is already published on GitHub (fork it first only if deploying your own copy)
2. https://share.streamlit.io - connect `lucifer0096/nz-job-hunt-toolkit`
3. Branch `main`
4. **Main file path:** `NZ-Jobs-Dashboard/app/app.py`
5. Requirements `NZ-Jobs-Dashboard/requirements.txt` (+ `requirements-jobhunt.txt` if deploying scraping; don't commit secrets; tracker `applications.xlsx` stays local and git-ignored - the repository can be public)
6. Cloud URL `https://nz-jobs-dashboard.streamlit.app`

Reboot + hard refresh if cached.

## Generated CV + cover letter output

Generated CV + letter files are written to `CV and Cover letter`.

- **Windows E drive:** `E:\CV and Cover letter`
- **WSL E drive:** `/mnt/e/CV and Cover letter`
- **Repo fallback when E drive is not mounted:** `NZ-Jobs-Dashboard/nz-job-hunt/CV and Cover letter`
- **Explicit override:** set environment variable `NZ_JOB_HUNT_OUTPUT_DIR` to the full output folder path.

DOCX CV output starts from your original master DOCX + preserves formatting/content; no original master CV is modified. Legacy outputs in `tailored_cvs/` are retained but new outputs use `CV and Cover letter`. Personal generated outputs are not committed.

**File naming:** `Rahul-Bhaskaran-<Role>-<Company>.docx` for the CV and `Rahul-Bhaskaran-<Role>-<Company>-cover-letter.docx` for the cover letter (hyphenated, spaces/symbols in role/company names become hyphens).

**Formatting + hyperlinks:** existing hyperlinks in your master CV/letter (email, LinkedIn, GitHub/portfolio) are preserved with their display text and targets; replacements also apply inside hyperlink runs. Newly inserted project paragraphs clone your master's own project title/body templates (style, justification, spacing, font size, bullet numbering) instead of the header style. Cover letters are rendered from your reference letters and the contact line's email/LinkedIn/GitHub entries are emitted as real hyperlinks with correct targets.

## Privacy + hygiene

- Local-first; no personal CVs committed; `Master CVs/` gitignored; `profile.json`, `applications.xlsx`, `scores.json`, `jds/`, `runs/`, `CV and Cover letter/`, `tailored_cvs/` (legacy), `cv_versions.json`, `letter_versions.json`, attachments, packages, snapshots may contain personal data - verify repo visibility; keep private or scrub
- No secrets in commits / logs / messages; secrets in env + platform secrets; `.env.example` names only; PII scan + secret scan masked; honest scan output; no external sending without explicit configuration; verify accuracy; no misrepresentation; no pressure
- Data retention + export + delete; deletion requires explicit `confirm=True` + explicit patterns; backup first; no destructive commands without approval; no `git lfs migrate` without explicit approval + backup + coordination
- Git LFS `.gitattributes` for `*.xlsx`, `*.xls`, `*.csv`, `*.RData`, `*.rdata`, etc. if shared + large; not migrated; local-only personal data doesn't need LFS
- Pre-commit hooks; branch protection on `main`; required checks; no force-push; PR review; run checks; screenshot checks; Node.js 20 deprecation warnings harmless
- No external company industry + website + ratings + salary benchmarks unless separate verified source; no fabricated PII in tests

## Source repo separation

This repo contains only the NZ Jobs Toolkit. The separate **data-portfolio** repo no longer contains NZ Jobs Dashboard, leftover tracker artifacts, `applications.xlsx`, NZ Jobs workflows, or NZ Jobs references.

## RUNBOOK

See [RUNBOOK.md](RUNBOOK.md).

## Credits / Inspiration

Some roadmap items were inspired by projects shared on
[AI Lounge](https://ai.lounge.ai) (reviewed Dec 2026). Inspiration for
planned features only — no code was copied.

- [Lazy Apply](https://ai.lounge.ai/p/from-my-own-job-hunt-lazy-apply-an-agent-that-tailors-dec-21-2026)
  by Ashish Shrivastava — local-first resume tailoring, ATS-safe DOCX/PDF
  export, zero-retention privacy stance.
- ResFlows by Akshay Palekar — zero-login CV + job-description match demo.
- CareerShield AI — fake/scam job-posting detection.
- JobHunt AI — one-click job-description capture via browser extension.

## License

MIT - see [LICENSE](LICENSE).
