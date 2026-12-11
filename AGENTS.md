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
- Personal data (profile, tracker, tailored documents, Master CVs) stays
  local. Never commit personal data, never push it, and never submit an
  application — Rahul submits every application personally.
- EY: already applied — never suggest re-applying.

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
- Output: DOCX only (Rahul converts to PDF himself when needed).
- Destination: `E:\CV and Cover letter\<Company>\` (Linux:
  `/mnt/e/CV and Cover letter/<Company>/`), one folder per company, files
  replaced in place — never add a new versioned copy alongside last time's.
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
- Run the tracker rebuild script after every tracker change, every time.
- Formatting: autofit columns to width, centre-aligned, exactly as Rahul
  last arranged it. Sheets: Applications, Filtered, Submitted,
  Needs User Input, Ready (Not Submitted), Skipped. Never delete a sheet,
  tab, file, or folder without Rahul's explicit confirmation in that message.
- Preserve Rahul's manual edits to either copy (for example names he types
  beside links). Rebuilds merge; they do not overwrite manual edits.
- After any edit: copy `applications.xlsx` and `scores.json` to both
  locations and verify matching SHA-256 hashes before reporting done.
  Report the hash.
- Never change a status to Applied or Submitted unless Rahul says so in
  that message. "Generated", "ready", and "applied" are different states.
- Scoring weights live in code constants (freshness-weighted, see the
  11 Dec sync-log entries). Do not re-decide weights in chat; change the
  constants only when Rahul asks.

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
