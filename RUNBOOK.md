# Runbook - NZ Jobs Toolkit

## Local run

```bash
git clone https://github.com/lucifer0096/nz-job-hunt-toolkit.git
cd nz-job-hunt-toolkit
pip install -r NZ-Jobs-Dashboard/requirements.txt
pip install -r NZ-Jobs-Dashboard/requirements-jobhunt.txt
python3 daily_job_hunt.py --limit 9999 --min-fit 60 --weeks-back 3
streamlit run NZ-Jobs-Dashboard/app/app.py
```

## Data freshness SLA

`NZ-Jobs-Dashboard/scripts/freshness_check.py` fails loudly (exit 1, red job)
when either signal is older than **48 hours**: the latest `Date Posted` in
`NZ-Jobs-Dashboard/data/gold/analyst_roles.parquet`, or the sync marker
(newest `fetched_time` in `data/silver/nz_master.parquet`, falling back to
the gold parquet's file mtime). It runs in the `sync-nz-jobs` workflow's
`check_app` job after dataset validation. Locally:

```bash
python3 NZ-Jobs-Dashboard/scripts/freshness_check.py --threshold-hours 48
```

Output is dates/counts only -- no personal data. A stale failure means the
scheduled sync stopped producing fresh rows; check the `Sync data` job log
and source adapters before assuming the boards are quiet.

## Checks

```bash
python3 NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts/selftest.py
python3 -m py_compile NZ-Jobs-Dashboard/app/app.py daily_job_hunt.py
# render check
```

## Workflows

- `daily-job-hunt` - scheduled 4x daily + dispatch
- `weekly-digest` - weekly digest
- `run-checks` - compile + render + selftest
- `screenshot-checks` - headless screenshot
- `run-app-check` - app check
- `sync-nz-jobs` - NZ job sync

## Privacy

- `Master CVs/` never committed; keep personal CVs local or in private repo
- `.env` never committed; `.env.example` only names
- `applications.xlsx`, `scores.json`, `jds/`, `runs/`, `profile.json` contain
  personal data; local-only and git-ignored, never committed
- secrets in GitHub `Settings > Secrets`; never in logs / commits
- verify accuracy; no fabricated claims; no misrepresentation

## Recovery

- `git pull origin main`
- `streamlit cache clear`
- rebuild tracker: `python3 tracker.py --workspace NZ-Jobs-Dashboard/nz-job-hunt init --force` (would wipe; backup first)
- re-scan: `python3 daily_job_hunt.py --weeks-back 3`
- failure alerts check workflow logs + source health checks + canary checks
- screenshot checks review artefacts

## Retention + export + delete

- export data inventory: `quality_privacy.export_data(workspace, out_path)`
- delete generated outputs only with `delete_data(workspace, patterns, confirm=True)`
- no destructive commands without explicit user approval
