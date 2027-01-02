# NZ Job Hunt — standing context (read this first, every time)

This file is the persistent memory for all NZ job-hunt work. Chat memory does
not survive model switches, quota fallbacks, or context compaction — this file
does. If anything in the conversation summary or your memory disagrees with
this file, this file wins. When the user gives a new standing instruction,
write it into this file in the same turn, then record a sync-log entry.

## Start ritual (before any NZ job-hunt work)

1. Read the tail of the shared sync log:
   `agent-sync show -r nz-job-hunt-toolkit -n 6`
   (file: `/home/rahul/.config/agents/state/nz-job-hunt-toolkit.md`)
2. Run `git status` in `/home/rahul/repos/nz-job-hunt-toolkit` and note what is
   uncommitted before touching anything.
3. If your model has just been switched, or the context has just been
   compacted, re-read this file and the sync log before generating anything.
4. Reference files beat recollection: for CV/cover-letter format, open the
   Basketball NZ reference package (below) before writing a word.

## Who does this work

- Default agent: `job-hunter` on `muse-ember-1.1-free`. Do not switch models
  mid-task; quota fallbacks are handled by the model-fallback plugin, and
  after any switch the Start ritual above applies again.
- GitHub issue-picker agent (`issue-picker` subagent, muse-ember-1.1-free;
  noted 2 Jan 2027, Rahul): in automatic mode
  (`AUTOMATIC_GITHUB_ISSUE_WATCH`) it watches this repo among others and
  implements the oldest ready open `[Muse]`/muse-labelled issue, one per
  run, in an isolated worktree off `origin/main` (claim marker + lockdir),
  verifying then pushing `HEAD:main` (never force-push) and closing with
  evidence. Job-hunter must not duplicate a claimed (marker <3h old) or
  in-flight picker issue, and must `git fetch` + rebase before pushing code
  because picker commits land on main independently. The picker never
  needs the private tracker submodule; an issue requiring it is treated as
  blocked per its rules.
- Personal data (profile, tracker, tailored documents, Master CVs) stays
  local. Never commit personal data, never push it, and never submit an
  application — Rahul submits every application personally.
- EY: already applied — never suggest re-applying.
- Experience basis (standing instruction, 12 Dec 2026): relevant field
  experience is 3.5 years (PowerSchool, Jul 2019–Jan 2023) plus ~1.5 years
  local NZ experience **not** in the field (AUT teaching/dissertation).
  The PowerSchool role was **SaaS implementation consulting** (Application
  Specialist / Implementation Consultant, 50+ institutions) — describe it
  as SaaS consulting experience where relevant; Rahul has no Deals/M&A
  consulting experience.
  `profile.json` therefore uses `seniority: intermediate` and
  `years_experience: 3.5`. Count the full 5 years only where the JD has no
  experience cap/range ceiling below 5 and the rest of the fit is strong
  enough not to drop the role over years alone; never present the local
  non-field years as field years. The support aspects of the PowerSchool
  role (client liaison, issue resolution, training and knowledge transfer)
  may be presented as application/customer support experience for helpdesk
  and service desk roles (16 Dec 2026); never invent a formal service-desk
  title, a ticketing system he did not use, or ITIL experience.

## CV and cover letter format (locked 11 Dec 2026, restored 12 Dec 2026)

- Reference package (format source of truth):
  - `E:\CV and Cover letter\Basketball NZ\Rahul-Bhaskaran-CV-Data-Insights-Analyst-Basketball-New-Zealand.docx`
  - `E:\CV and Cover letter\Basketball NZ\Rahul-Bhaskaran-Data-Insights-Analyst-Basketball-New-Zealand-cover-letter.docx`
  (Linux paths: `/mnt/e/CV and Cover letter/Basketball NZ/...`) Do not modify
  these reference files.
- Clone the master's formatting: preserve original content, order, styles,
  fonts, theme, page setup, numbering, and hyperlinks. Insert only verified
  matched keywords/evidence; reorder only within contiguous bullet blocks.
- Styles: Heading 1 for headings, Normal (Web) body, Calibri 10.5 pt,
  1-inch margins. Hyperlinks must work in the finished DOCX.
- Cover letters: detailed, honest "why I am a good fit" built from JD
  evidence. JD-specific opening — no generic openings. Company paragraph from
  the JD. State genuine gaps honestly; never invent experience, metrics, or
  claims. Evidence lines are full verified lines, not invented summaries.
- Voice (standing instruction, 12 Dec 2026): cover letters must sound human
  and genuine, not AI-written. Use contractions, varied sentence length and
  plain spoken phrasing; ground it in one or two specific concrete moments
  from verified evidence. Avoid template structures, tool/technique
  inventories, JD phrase-echoing and polished parallel lists. Read-aloud
  test: if it sounds like a generated template, rewrite before saving.
  Keep this in mind going forward for anything drafted for Rahul: no
  AI-sounding jargon or buzzwords (e.g. leverage, utilize, delve,
  passionate, dynamic, robust, spearhead, synergy, cutting-edge) — use
  plain words a person would actually say. Before saving, proofread:
  NZ spelling (not US) and grammar checked, and em dashes used only
  when necessary — prefer commas, colons or full stops.
- ATS optimisation (standing instruction, 12 Dec 2026): for every tailored
  CV, check ATS keyword coverage against the JD and improve it by truthfully
  rewording existing verified content to match JD keywords/phrasing where
  the evidence genuinely supports it; then regenerate/report the updated ATS
  score. Never exaggerate, invent claims, or keyword-stuff unproven terms;
  genuine gaps (e.g. no aged-care domain experience) stay honest gaps.
  Report old → new ATS with the component breakdown.
- Portfolio project swaps (standing instruction, 12 Dec 2026): Rahul has
  given permission to switch the projects shown in a tailored CV for ones
  that align more closely with the JD. All of his projects live in public
  GitHub repos under `github.com/lucifer0096` (`data-portfolio`,
  `Messy-dataset`, `FPL-Analytics`, `NBA-Analytics`, `IPL-Analytics`,
  `Formfill-AI`, `CodeBase_EcoPrompt`, and the data-cleaning repos). Read a
  project's README before describing it and keep every claim and figure to
  what the repo actually shows; never invent metrics. Master CVs stay as
  they are unless Rahul asks.
- No tailored CVs or cover letters unless Rahul explicitly asks for them in
  that message (standing instruction, 12 Dec 2026). Default end-to-end work
  is tracker + scores updated for his review (Match/ATS/Freshness/Priority,
  Filtered/Ready views); updating the Master CVs with truthful keyword
  rewording is allowed. Reaffirmed 22 Dec 2026: ranking, shading, lists and
  tracker updates never imply pack creation — build CV/cover-letter
  packages only when Rahul asks for that specific role(s).
- Header location (standing instruction, 12 Dec 2026): check the JD's
  stated location for each role and put **that** at the top of the CV and
  cover letter, formatted "`<Place>, New Zealand`" (e.g.
  `Wellington, New Zealand` for Wellington roles, `Auckland, New Zealand`
  for Auckland roles, and the JD's city for Hamilton/Tauranga/etc.) — not
  Rahul's current home location, and never default to Wellington.
- Relocation and urgency (standing instruction, 12 Dec 2026): Rahul does not
  mind relocating anywhere in New Zealand, so never down-rank or skip a role
  for being outside Auckland/Wellington; rank on fit, pay and closing date
  instead. He wants a job, so volume and speed beat perfect fit: keep a deep
  Ready list, apply in closing-date order, and do not withhold a role
  because the fit is not ideal as long as it is genuinely an analyst/BA kind
  of role he could do.

- Output: DOCX only (Rahul converts to PDF himself when needed).
- Destination: `E:\CV and Cover letter\<Company>\` (Linux:
  `/mnt/e/CV and Cover letter/<Company>/`), one folder per company, files
  replaced in place — never add a new versioned copy alongside last time's.
  If a folder for that company already exists (including under a variant
  name such as ANZ / ANZ New Zealand / ANZ Bank New Zealand Limited), add
  the packets to the existing folder instead of creating a new one
  (standing instruction, 22 Dec 2026).
  File names: `Rahul-Bhaskaran-<Role>-<Company>.docx` for the CV and
  `Rahul-Bhaskaran-<Role>-<Company>-cover-letter.docx` for the letter, unless
  the company folder already uses the established pattern.
- Never save generated documents only inside the repo: the E-drive folder is
  what Rahul opens. If a file is not visible in `E:\CV and Cover letter`,
  the task is not done.

## Tracker rules (locked)

- Two canonical copies, always kept identical:
  - repo: `/home/rahul/repos/nz-job-hunt-toolkit/NZ-Jobs-Dashboard/nz-job-hunt/applications.xlsx` and `scores.json`
  - E-drive (the copy Rahul opens in Excel):
    `/mnt/e/NZ-Jobs-Dashboard/nz-job-hunt/applications.xlsx` and `scores.json`
  This pair is the exception to the "do not work in /mnt/e copies" rule in
  the shared rulebook — syncing these files is required.
- Git ↔ Windows sync (standing instruction, 12 Dec 2026): after every
  change — (1) rebuild the tracker, (2) mirror `applications.xlsx`,
  `scores.json`, `profile.json` and any edited Master CVs to their
  E-drive copies and verify matching hashes, (3) copy changed code
  (`app/`, `scripts/`, skill scripts) to the E-drive project copy,
  (4) `git fetch` first, commit code changes and push (rebase onto
  `origin/main` if the daily workflow has pushed meanwhile). The GitHub
  remote is **public**: personal-data files are synced repo↔E-drive only
  and must not be newly committed/pushed; code is what syncs to git.
  `applications.xlsx` specifically is untracked + gitignored (removed
  from git 12 Dec 2026) — it lives only in the repo working copy and the
  E-drive copy, and the daily workflow must not re-add it.
- Run the tracker rebuild script after every tracker change, every time.
- JD harvest completeness: the daily workflow runs
  `NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts/fetch_missing_jds.py`
  after the hunt, which fetches JD files for any parquet `apply_url` that
  does not yet have one (one request at a time, 10s delay, to avoid LinkedIn
  ~429 rate limits). The script is idempotent: already-fetched URLs are
  skipped. The workflow timeout is 60 minutes to allow the sweep.
- Daily unattended pull (standing instruction, 28 Dec 2026, Rahul: the hunt
  must pull every day even when Rahul is not physically running it): systemd
  user timer `nz-job-hunt-daily.timer` fires
  `~/.local/share/nz-job-hunt-daily/run_daily.sh` daily at 08:15 NZDT
  (`Persistent=true`, so a missed run catches up at next login/boot). The
  runner and its persistent pipeline scripts (SEEK browser pull, link
  checker, scope import, ATS pass, mark_ready/audit_ready, audit_dates,
  mirror) live in `~/.local/share/nz-job-hunt-daily/scripts/` — not in
  `/tmp/opencode/` (wiped between sessions) and not in the repo. Logs:
  `~/.local/state/nz-job-hunt/daily-YYYY-MM-DD.log`. Runner order: refresh
  CI parquet → daily hunt → SEEK browser fallback on API 403 → JD sweep →
  full scoring → browser link-check of in-scope missing candidates (import
  only verified LIVE) → ATS pass → Ready mark/audit → date refresh →
  E-drive mirror + hash verify → restore CI-owned parquet → sync-log note.
  EY detection in the pipeline scripts must match `EY NZ` variants, not only
  exact `EY` (fixed 28 Dec 2026 after an EY NZ row reached Ready). The
  dashboard parquet comes from CI's 07:00 NZDT sync; the tracker xlsx from
  this local run; both update daily without a manual run.
- Tracker routine moving forward (standing instruction, 2 Jan 2027, Rahul):
  just run the pipeline and keep the jobs list (Applications / Filtered /
  Ready) updated. Rahul uses Muse to apply for jobs from the Ready
  (Not Submitted) list, so Ready accuracy (gate, expiry demotions,
  verified-live imports) is the priority. Do not refresh or maintain the
  Appendix - Companies tab unless Rahul explicitly asks — routine daily
  runs skip `companies.py` entirely.
- Tracker GitHub sync (standing instruction, 2 Jan 2027, Rahul): the tracker
  syncs to a **private** GitHub repo (`lucifer0096/nz-job-hunt-tracker`),
  mounted in this public repo as a submodule at
  `NZ-Jobs-Dashboard/nz-job-hunt/tracker-private/`. The daily runner copies
  `applications.xlsx` + `scores.json` there and pushes; the public repo
  receives only submodule pointer bumps (`.gitmodules`) — never tracker
  contents. `profile.json` is never synced (CI secret). GitHub has no
  per-folder privacy: do not commit tracker files directly to this public
  repo. Each sync also exports the Ready sheet to `ready.csv`/`ready.json`
  in the private repo (`export_ready.py`, #30 — Muse reads those), and
  every tracker rebuild ingests `applied-log.csv` from the private repo
  (`tracker.py` `_ingest_applied_log`, #31): log rows matched by URL in
  notes or normalised company+role are marked Submitted with the log date
  and channel so applied roles leave Ready; ambiguous/unmatched rows are
  reported, never silently dropped.
- SEEK fetch fallback (standing instruction, 22 Dec 2026): if the SEEK
  search API (`sync_nz_jobs.py` `fetch_seek_dataframe`) returns HTTP 403 in
  a run, do not rely on the stale HF mirror and never run a SEEK-only sync
  (it would overwrite the parquet). Pull SEEK through headless Chromium
  instead (the `browser_sources.py` Playwright pattern): search pages embed
  per-job JSON (jobId, title, advertiser, listingDate) and job pages render
  full text. Implementation: `/tmp/opencode/seek_browser_run.py` — keywords
  from `job_taxonomy.SEARCH_KEYWORDS`, 3 pages each; fetch full ads only for
  listing dates on/after the last successful SEEK intake (or a 4-week
  window) that are not already on disk; write fetch_jd-format JD files; stop
  after 3 consecutive challenge/short pages; then the normal scoring →
  import-scores → ATS → Ready pipeline. `/tmp` may be cleaned between
  sessions — recreate the script from this description and the sync log
  (22 Dec 2026 run: 620 stubs, 212 ads saved, 0 failures) if it is missing.
- The daily CI job needs the repository secret `PROFILE_JSON_SECRET`
  (raw JSON of `profile.json`). The workflow writes it to a
  runner-local, git-ignored `profile.json`; the secret value is never
  committed. It is now set for the repo (13 Dec 2026).
- Formatting: autofit columns to width, centre-aligned, exactly as Rahul
  last arranged it. Sheets: Applications, Filtered, Not Fit, Expired,
  Submitted, Ready (Not Submitted). Never delete a sheet,
  tab, file, or folder without Rahul's explicit confirmation in that message.
- Appendix tab (12 Dec 2026): the last sheet of `applications.xlsx` is
  `Appendix - Companies` — NZ employers, careers-page links, live opening
  counts and how many of those openings are analyst/BI/data roles Rahul
  could do. Generated by
  `NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts/companies.py`
  (`--refresh` rescans, `--list` prints); never hand-edit the sheet, edit
  the `SEED` list in that script instead. Count tiers: `seek` = exact count
  of that employer's SEEK advertiser ads; an ATS name (workday, ashby, ...)
  = exact count from the employer's own board API; `html` = approximate,
  scraped from the careers page and shown with a leading `~`; `manual` =
  link only. The rebuild preserves the tab and keeps it last.
  Blank Openings/Relevant means unknown (feed unreadable) — never `0`
  (fixed 16 Dec 2026: the writer used to print `~0`/`0` for failed probes).
  SEEK advertiser discovery needs a name ratio of at least 0.90 so near-names
  do not match (16 Dec 2026: SBS Bank had matched ASB Bank's advertiser).
- Company check frequency (standing instruction, 13 Dec 2026): a plain
  `--refresh` only re-probes companies that have not been checked within
  the last 7 days (`--max-age`, default 7). Pass `--max-age 0` for a
  deliberate full recheck, or `--only "X,Y"` for a single company.
  The per-company progress output includes a progress bar and percent
  (`[ n/total] ####------ 45%`), saved every 10 companies.
- Filtered sheet: every role at or above threshold (Match ≥ 60 and
  ATS ≥ 70), no top-N cap (standing instruction, 12 Dec 2026) — except
  citizen/PR-only roles (Eligibility Blocked), which go to Not Fit
  however high they score.
- Data-related roles in the master list (standing instruction, 14 Dec 2026):
  the Applications master list carries every data-related role, even when
  its Match is below the 60 import threshold. Rahul gave the agent
  discretion over the exact scope: titles containing "data" (Data Analyst,
  Data Engineer, Data Scientist, Data Lead, Data Consultant, Data
  Migration, Data & AI, Data Platform, etc.) plus analytics analyst titles
  such as "Customer Advanced Analytics Analyst" are force-imported; roles
  whose work is like a data analyst, business analyst or application
  specialist qualify, while unrelated analyst titles (Process Automation
  Analyst, Project Controller / Cost Analyst) do not. Helpdesk, service
  desk and support analyst roles also qualify (standing update, 16 Dec
  2026, at Rahul's instruction): his PowerSchool client-support work is
  presented as application/customer support experience for those roles.
  The Filtered tab still applies the threshold gate (Match ≥ 60 and
  ATS ≥ 70): forced rows below it land in Not Fit, and the best roles
  that meet the gate are what goes on the Ready (Not Submitted) tab.
  Import with `tracker.add_row` (status Shortlisted) so rows dedupe by
  URL key; the regular JD fetch/import must not skip these roles.
- Ready (Not Submitted) auto-population (standing instruction, 14 Dec 2026):
  every in-scope role (data work, business or analytics analyst work,
  application specialist work, helpdesk/service desk/support analyst work
  from 16 Dec 2026) that meets the gate (Match ≥ 60 and
  ATS ≥ 70) is marked `Ready (not submitted)` automatically, so the Ready
  tab is the applyable list. Expired ads, eligibility-blocked roles, applied
  or submitted rows, parked (Skipped / Not fit) rows, and EY roles (already
  applied) are left alone. Being on Ready is not an application: the agent
  never submits anything. Applications (master), Ready and Filtered sort
  by seniority tier first (junior/intermediate/normal analyst ads ahead
  of Senior ads, ahead of Lead/Principal/Manager/Head ads — 22 Dec 2026,
  Rahul: senior-titled roles go down in preference), then Priority Score
  descending within tier; Submitted stays Date-descending.
  The top 10 rows on Ready and Filtered carry graduated green row fills
  (darkest at #1 fading to pale at #10, 22 Dec 2026); closing-soon cell
  colours still overlay on top of the gradient.
- Expiry gate on Filtered (standing instruction, 13 Dec 2026): a role whose
  `Date Closing` has passed while Rahul has not applied leaves Filtered — an
  expired ad is not actionable. Applied/Submitted roles are exempt, and a
  blank or unparseable closing date never hides a role. The master row is
  never deleted: it stays in Applications (and is still not added to Not Fit,
  which stays about fit, eligibility and parked roles). Implemented in
  `tracker.py` as `closing_passed()` + `_expired_unapplied()`; covered by
  `tests/test_tracker_discovery.py::test_expired_unapplied_role_leaves_filtered`.
- Expired tab (standing instruction, 13 Dec 2026): the `Expired` tab lists
  every master row whose `Date Closing` has passed and whose status is not
  Applied/Submitted. Most recently closed first. It sits after Not Fit and
  before the group tabs; the Appendix stays last. Rows also appear on the
  Expired tab if they are parked or blocked for other reasons.
- ATS scores must be measured, not copied (13 Dec 2026): `add_row` falls back
  to copying Match into the ATS column when no ATS number is supplied, and
  the daily import never supplies one. Any imported row therefore needs a real
  `ats_score.py` pass (CV vs JD, rubric hard 60 / title 10 / soft 10 /
  experience 10 / format 10) before its ATS figure is trusted or quoted.
- Not Fit sheet (12 Dec 2026, replaces the old Needs User Input tab):
  every master role below threshold (Match < 60 or ATS < 70) plus every
  citizen/PR-only blocked role, worst Match first. The Skipped tab was
  removed 12 Dec 2026 at Rahul's instruction (no separate tab; there is
  no status-based skip list).
- Colour coding (12 Dec 2026): Applications master rows carry an entire-row
  light fill by Match Score, red (low, ~40) through yellow (~70) to green
  (100), re-applied on every rebuild in `tracker.py`
  (`_color_code_master_rows`). Job URL hyperlink targets are re-forced from
  the displayed URL on every rebuild (22 Dec 2026 fix: the master-sort
  snapshot left stale targets from pre-sort row positions, so clicks opened
  the wrong job — 456 wrong + 258 missing repaired; `_repair_url_hyperlinks`).
- Link checks before adding (standing instruction, 22 Dec 2026): verify
  every new Job URL in a browser (Playwright) BEFORE importing it into
  the tracker — page loads, title/company match the scored item, no
  closed/no-longer-accepting markers, Apply control present. Import only
  verified-live links; unverifiable or blocked links stay out of Ready
  until checked. Re-check links the same way before sending Rahul any
  top-N list (ads close and board blocks rotate). Tool:
  `/tmp/opencode/check_links.py` (recreate from AGENTS.md + sync log if
  `/tmp` was cleaned).
- Date refresh every run (standing instruction, 22 Dec 2026): after each
  hunt/import cycle and before mirroring, re-verify every row's Date Posted
  and Date Closing against JD evidence (`/tmp/opencode/audit_dates.py
  --apply`: explicit "Posted Xd ago" + fetched_at for posted dates;
  structured valid_through for closings; text-extracted closings only when
  not already past at fetch). Fix JD metas and tracker cells, then rebuild
  so Freshness/Priority/Expiry recompute, and run the Ready audit.
  Rationale: stored posted dates drift (fetch-date stamps overstated 121
  rows on 22 Dec 2026, inflating Freshness and Priority). Recreate the
  script from this description + sync log if `/tmp` was cleaned.
- Closing-soon colour (15 Dec 2026): the Date Closing cell in every tab is
  filled red when the ad closes within 3 days and amber within 7 days (bold
  dark text), so an imminent deadline stands out from the Match Score row
  colour. Implemented in `tracker.py` as `closing_soon_fill()`; past and
  unknown dates get no highlight. Live Excel conditional formatting rules
  (`_apply_conditional_formatting`, 16 Dec 2026) mirror the same warnings
  between rebuilds — Date Closing within 3/7 days, Eligibility Blocked,
  Experience Fit cap-risk/short, Salary Band below floor, Priority ≥ 90,
  Match < 60 and ATS < 70 — so the sheets stay correct without manual
  sorting or filtering.
- Eligibility gate (12 Dec 2026): final tracker column `Eligibility`
  (Pass / Check: … / Blocked: …) computed from JD text on every rebuild.
  It is a hard gate, not blended into Match/Priority — citizen/PR-only
  and Top-Secret-clearance roles show Blocked even if their scores are high.
  Govt-board ads stating no work-rights wording at all show
  `Check: no work-rights wording in ad` rather than Pass (16 Dec 2026):
  most govt ads carry any citizenship/residency restriction only in the
  application form, which the JD fetch does not capture (only 9 of 86
  govt JD texts mention work rights). Check stays applyable; the amber
  conditional formatting flags it for a human check at apply time.
- Experience Fit + Salary Band flags (12 Dec 2026): categorical tracker
  columns computed from JD text on every rebuild, not blended into scores.
  Experience Fit = `Meets (3.5y)` / `Needs full 5y` (no JD cap/range
  ceiling below 5) / `Cap-risk (<5y)` / `Short (6+y)` / `Not stated`.
  Salary Band vs profile target = `Below floor` / `At floor` /
  `Within target` / `Above target` / `Not stated`.
- Preserve Rahul's manual edits to either copy (for example names he types
  beside links). Rebuilds merge; they do not overwrite manual edits.
- After any edit: copy `applications.xlsx` and `scores.json` to both
  locations and verify matching SHA-256 hashes before reporting done.
  Report the hash.
- Never change a status to Applied or Submitted unless Rahul says so in
  that message. "Generated", "ready", and "applied" are different states.
- Scoring weights live in code constants (freshness-weighted, see the
  11 Dec sync-log entries). Do not re-decide weights in chat; change the
  constants only when Rahul asks. Seniority curve is asymmetric (22 Dec
  2026, Rahul): ads senior to profile seniority lose Match points faster
  than junior ads (`score.py` `_seniority_score`; weights unchanged).

## Memory and handoff rules

- End every finished piece of work with a sync-log entry:
  `agent-sync note -r nz-job-hunt-toolkit "<what changed, what is verified, what is next>"`
  (or the `/sync` command).
- New standing instructions from Rahul go into this file the same turn.
  Chat-only instructions are considered not recorded.
- One writer per file at a time. If the sync log shows another agent
  mid-task on the same files, say so and wait rather than overwriting.
- Scratch/one-off scripts created while investigating belong in
  `/tmp/opencode/`, never in the repository root. Delete scratch scripts
  from the repo before reporting done.

## Still-open loop at time of writing (12 Dec 2026)

- Confirm the two tracker copies are reconciled (one manual edit exists on
  the E-drive Filtered sheet) and hash-identical.
- Plunket CV + cover letter and the Convergence cover letter were
  regenerated on 12 Dec morning after a format drift; confirm they match
  the locked format above before Rahul submits them.
