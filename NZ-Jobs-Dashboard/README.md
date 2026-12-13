# NZ Jobs Dashboard

Inside the **nz-job-hunt-toolkit** repo. Full documentation: repo root `README.md`. App + toolkit details live there; this file is a short pointer.

## App

```bash
cd /home/rahul/repos/nz-job-hunt-toolkit   # or your clone path
streamlit run NZ-Jobs-Dashboard/app/app.py
```

Open http://localhost:8501. Cloud: `https://nz-jobs-dashboard.streamlit.app`. Streamlit Cloud **main file path:** `NZ-Jobs-Dashboard/app/app.py`. Repo `lucifer0096/nz-job-hunt-toolkit`, branch `main`.

## Run scan + scoring + tracker

```bash
# From repo root, NOT NZ-Jobs-Dashboard
python3 daily_job_hunt.py --limit 9999 --min-fit 60 --weeks-back 3
```

Scans jobs posted in previous **3 weeks**; matching `Match >= 60` + `ATS >= 70`; no job limit (`9999`); sources SEEK + Trade Me + LinkedIn + NZ Government + apply-link + fallback; score against `nz-job-hunt/profile.json` + private `Master CVs/`; write `nz-job-hunt/applications.xlsx`, `nz-job-hunt/scores.json`, `nz-job-hunt/jds/`, `nz-job-hunt/runs/` — all local-only and git-ignored, never committed.

**Tracker sheets:** Summary, Applications (master), Filtered (matching), Not Fit (below-threshold), Submitted, Ready (Not Submitted), Interviews & Outcomes.

**Key columns:** Date · Company · Job Title · Source · Job URL · Location · Work Mode · Match Score · Resume Used · Cover Letter · Status · Notes · ATS Score · Date Posted · Date Closing. Others rendered.

**App tabs:** Overview · Discovery · Job Market · Tracker · Reporting · Automation · Quality + Privacy.

## Workflow + checks

`.github/workflows/daily-job-hunt.yml` - scheduled **4x daily** at 6h intervals + dispatch; tracker + scores + JDs + runs commit; artifact; snapshot; failure alert.

Scheduled (UTC) `0 5`, `0 11`, `0 17`, `0 23` = Auckland NZDT **6pm / 12am / 6am / 12pm**.

Other workflows: `weekly-digest`, `run-checks`, `screenshot-checks`, `run-app-check`, `sync-nz-jobs`.

**Verified passed:** Run Checks, Screenshot Checks, Weekly Digest.

Checks:
```bash
python3 -m unittest discover -s tests -p "test_*.py"     # 59 tests
python3 NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts/selftest.py
python3 NZ-Jobs-Dashboard/scripts/render_check.py
```

## Sources + profile + CVs

Sources registered honestly active/fallback/stub/blocked. Profile `nz-job-hunt/profile.json`. Safe template `nz-job-hunt/profile.example.json`. Master CVs `Master CVs/` or `nz-job-hunt` sibling or env `NZ_MASTER_CVS`; supported `.docx` `.md` `.txt` `.html` `.pdf` (`.pdf` needs `pypdf`); **not committed**.

**Personal data** - `profile.json`, `applications.xlsx`, `scores.json`, `jds/`, `runs/`, `CV and Cover letter/`, `tailored_cvs/` (legacy), `cv_versions.json`, `letter_versions.json`, `Master CVs/`, attachments, packages - **local-only and git-ignored**. These paths were removed from tracked git history on 13 Dec 2026, so this repository can stay public provided they are never added again; re-run `git status --ignored` before publishing anything. No invented experience, claims, salary, dates, sizes, sources, results. Honestly marks **Not specified** when unknown.

## Scripts + modules

- app `app/app.py`
- `nz-job-hunt/` workspace
- `.opencode/skills/nz-job-hunt/scripts/` - score, tracker, fetch, matching, discovery, cv_prep, apply_workflow, reporting, automation, quality_privacy, selftest
- `scripts/` - sync_nz_jobs, browser_sources, job_taxonomy, render_check, save_run_snapshot, weekly_digest, screenshot_check, etc.
- rendered JDs in `nz-job-hunt/jds/` (local, git-ignored)

## Runbook + hygiene

Repo root `RUNBOOK.md`. `.env.example`. Pre-commit. Branch protection. LFS guidance. PII + secret scan + retention + export + delete + confirmation. `.env` + GitHub secrets; no secrets logged. Local-first + honest.

## License

MIT - repo root `LICENSE`.
