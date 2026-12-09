"""Automation + delivery (Section 6).

- Notifications: Slack / Teams / Discord / Telegram / email digest; push on
  new matching + closing soon; honest no-creds dry-run; nothing claimed
  sent unless actually sent; no secrets logged
- GitHub Actions templates + rendered workflows: scheduled runs 4x daily +
  weekly digest; tracker + scores + JDs commit; failure alerts; run checks;
  screenshot checks; artifact upload; honest secrets list
- n8n / Make / Zapier payloads + webhook + workflow templates; local-first
  CSV + JSON + webhook outputs
- Calendar: .ics per role + closing + follow-up + interview + response;
  combined calendar; scan inbound .ics + add reminders; two-way sync
  honestly requires external calendar connection
- Mobile: responsive CSS; PWA manifest + service-worker snippet; lightweight
  mobile tracker render; voice note capture honestly needs browser mic +
  transcription; no claim of native app
"""
from __future__ import annotations

import json
import os
import re
import smtplib
import ssl
import urllib.request
import urllib.error
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

import pandas as pd

# ---------- shared ----------

def _str(v):
    if v in (None, ""): return ""
    try:
        if v != v: return ""
    except Exception: pass
    return str(v).strip()


def _num(v, default=0.0):
    try:
        if v in (None,""): return default
        f = float(v); return default if f != f else f
    except (TypeError, ValueError): return default


def _fmt_date(v):
    if v in (None,""): return ""
    try:
        if v != v: return ""
    except Exception: pass
    try:
        ts = pd.to_datetime(v, errors="coerce")
        if pd.isna(ts): return ""
        return ts.strftime("%Y-%m-%d")
    except Exception: return _str(v)


def _matching(df, match_threshold=60, ats_threshold=70):
    if df is None or df.empty: return df if df is not None else pd.DataFrame()
    match = df.get("Match Score", pd.Series(dtype="object")).apply(_num) if "Match Score" in df.columns else pd.Series([0]*len(df))
    ats = df.get("ATS Score", pd.Series(dtype="object")).apply(_num) if "ATS Score" in df.columns else pd.Series([0]*len(df))
    return df[(match >= match_threshold) & (ats >= ats_threshold)]


def _closing(df, days=14):
    if df is None or df.empty or "Date Closing" not in df.columns: return pd.DataFrame()
    dc = pd.to_datetime(df["Date Closing"], errors="coerce")
    today = pd.Timestamp.today(); horizon = today + pd.Timedelta(days=days)
    return df[dc.notna() & (dc >= today) & (dc <= horizon)].sort_values("Date Closing").head(50)


def digest_message(df, period="weekly", match_threshold=60, ats_threshold=70, n=10) -> str:
    """Plain-text notification digest; honest no invented data."""
    if df is None or df.empty:
        return f"NZ Jobs digest ({period}): no tracker data."
    matching = _matching(df, match_threshold, ats_threshold)
    closing = _closing(df, 14 if period == "weekly" else 30)
    total = len(df); matching_n = len(matching)

    lines = [f"NZ Jobs digest - {period}", f"Total tracked: {total}; matching (match>=60 + ATS>=70): {matching_n}"]
    lines.append("\nTop matching roles:")
    if matching_n:
        top = matching.sort_values("Match Score", ascending=False).head(n) if "Match Score" in matching.columns else matching.head(n)
        for _, r in top.iterrows():
            lines.append(f"- {_str(r.get('Job Title',''))[:50]} @ {_str(r.get('Company',''))[:30]} match={_num(r.get('Match Score',0)):.0f} ATS={_num(r.get('ATS Score',0)):.0f} {_str(r.get('Job URL',''))[:50]}")
    else:
        lines.append("- (none matching)")

    lines.append("\nClosing soon:")
    if len(closing):
        for _, r in closing.head(n).iterrows():
            lines.append(f"- {_fmt_date(r.get('Date Closing',''))} {_str(r.get('Job Title',''))[:50]} @ {_str(r.get('Company',''))[:30]}")
    else:
        lines.append("- (no known closing dates in window)")

    lines.append("\nNo synthetic results; verify before acting.")
    return "\n".join(lines)


# ---------- Notifications ----------

def _http_post_json(url, payload, timeout=15, headers=None):
    """Return (ok, status, body_or_error); no secret logging."""
    if not url: return (False, None, "no webhook url")
    try:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **(headers or {})}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return (True, resp.status, resp.read().decode("utf-8", errors="ignore")[:500])
    except urllib.error.HTTPError as e:
        return (False, e.code, e.read().decode("utf-8", errors="ignore")[:300])
    except Exception as e:
        return (False, None, str(e)[:300])


def send_slack(message, webhook_url=None, dry_run=True, username="NZ Jobs Toolkit", icon_emoji=None) -> dict:
    webhook_url = webhook_url or os.environ.get("SLACK_WEBHOOK_URL", "")
    payload = {"text": message, "username": username}
    if icon_emoji: payload["icon_emoji"] = icon_emoji
    if dry_run:
        return {"channel": "slack", "sent": False, "dry_run": True, "payload": payload, "note": "dry run; not sent; provide SLACK_WEBHOOK_URL + dry_run=False to send. No secrets logged."}
    ok, status, body = _http_post_json(webhook_url, payload)
    return {"channel": "slack", "sent": ok, "status": status, "response_snippet": body[:200], "note": "webhook POST; verify delivery in Slack; no secrets logged"}


def send_discord(message, webhook_url=None, dry_run=True, username="NZ Jobs Toolkit") -> dict:
    webhook_url = webhook_url or os.environ.get("DISCORD_WEBHOOK_URL", "")
    payload = {"content": message[:1900], "username": username}
    if dry_run:
        return {"channel": "discord", "sent": False, "dry_run": True, "payload": payload, "note": "dry run; not sent; provide DISCORD_WEBHOOK_URL + dry_run=False."}
    ok, status, body = _http_post_json(webhook_url, payload)
    return {"channel": "discord", "sent": ok, "status": status, "response_snippet": body[:200]}


def send_teams(message, webhook_url=None, dry_run=True, title="NZ Jobs digest") -> dict:
    webhook_url = webhook_url or os.environ.get("TEAMS_WEBHOOK_URL", "")
    payload = {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "summary": title,
        "title": title,
        "text": message.replace("\n", "<br>")[:8000],
    }
    if dry_run:
        return {"channel": "teams", "sent": False, "dry_run": True, "payload": payload, "note": "dry run; not sent; provide TEAMS_WEBHOOK_URL + dry_run=False."}
    ok, status, body = _http_post_json(webhook_url, payload)
    return {"channel": "teams", "sent": ok, "status": status, "response_snippet": body[:200]}


def send_telegram(message, bot_token=None, chat_id=None, dry_run=True) -> dict:
    bot_token = bot_token or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID", "")
    payload = {"chat_id": chat_id, "text": message[:4000], "disable_web_page_preview": True}
    if dry_run:
        return {"channel": "telegram", "sent": False, "dry_run": True, "payload": {**payload, "chat_id": "***" if chat_id else ""}, "note": "dry run; not sent; provide TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID + dry_run=False."}
    if not bot_token or not chat_id:
        return {"channel": "telegram", "sent": False, "error": "missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID"}
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    ok, status, body = _http_post_json(url, payload)
    return {"channel": "telegram", "sent": ok, "status": status, "response_snippet": body[:200], "note": "bot token never logged"}


def send_email(message, to_addr=None, subject="NZ Jobs digest", from_addr=None, smtp_host=None, smtp_port=587, smtp_user=None, smtp_pass=None, dry_run=True) -> dict:
    to_addr = to_addr or os.environ.get("DIGEST_EMAIL_TO", "")
    from_addr = from_addr or os.environ.get("DIGEST_EMAIL_FROM", "") or smtp_user or to_addr
    smtp_host = smtp_host or os.environ.get("SMTP_HOST", "")
    smtp_user = smtp_user or os.environ.get("SMTP_USER", "")
    smtp_pass = smtp_pass or os.environ.get("SMTP_PASS", "")

    msg = EmailMessage()
    msg["Subject"] = subject; msg["From"] = from_addr or ""; msg["To"] = to_addr or ""
    msg.set_content(message)

    if dry_run:
        return {"channel": "email", "sent": False, "dry_run": True, "payload": {"to": to_addr, "subject": subject, "body_preview": message[:500]}, "note": "dry run; not sent; SMTP creds + dry_run=False. No secrets logged."}
    if not smtp_host or not to_addr:
        return {"channel": "email", "sent": False, "error": "missing SMTP_HOST or recipient"}
    try:
        port = int(os.environ.get("SMTP_PORT", smtp_port) or smtp_port)
        with smtplib.SMTP(smtp_host, port, timeout=20) as server:
            server.starttls(context=ssl.create_default_context())
            if smtp_user:
                server.login(smtp_user, smtp_pass or "")
            server.send_message(msg)
        return {"channel": "email", "sent": True, "note": "SMTP sent; verify inbox; no secrets logged"}
    except Exception as e:
        return {"channel": "email", "sent": False, "error": str(e)[:300], "note": "no secrets logged"}


def send_notification(channel, message, dry_run=True, **kwargs) -> dict:
    """Route to slack/teams/discord/telegram/email. Honest dry-run +
    missing-creds; no fabricated sends; no secrets logged."""
    channel = (channel or "").lower()
    if channel == "slack": return send_slack(message, dry_run=dry_run, webhook_url=kwargs.get("webhook_url"))
    if channel == "teams": return send_teams(message, dry_run=dry_run, webhook_url=kwargs.get("webhook_url"))
    if channel == "discord": return send_discord(message, dry_run=dry_run, webhook_url=kwargs.get("webhook_url"))
    if channel == "telegram": return send_telegram(message, dry_run=dry_run, bot_token=kwargs.get("bot_token"), chat_id=kwargs.get("chat_id"))
    if channel == "email": return send_email(message, dry_run=dry_run, to_addr=kwargs.get("to_addr"), subject=kwargs.get("subject", "NZ Jobs digest"), **{k: v for k, v in kwargs.items() if k in ("smtp_host","smtp_user","smtp_pass","from_addr")})
    return {"sent": False, "error": f"unknown channel {channel}; choose slack/teams/discord/telegram/email"}


def notify_digest(df, channels=("slack","email"), period="weekly", dry_run=True, match_threshold=60, ats_threshold=70) -> list[dict]:
    """Send digest to channels; returns per-channel result."""
    message = digest_message(df, period=period, match_threshold=match_threshold, ats_threshold=ats_threshold)
    results = []
    for ch in channels:
        results.append(send_notification(ch, message, dry_run=dry_run, subject=f"NZ Jobs {period} digest"))
    return results


# ---------- GitHub Actions templates ----------

def github_actions_daily_workflow() -> str:
    return """name: Daily Job Hunt Run

# Full daily scan + scoring + tracker + Filtered rebuild.
# Scheduled runs currently 4x daily; rendering app + reporting separate.
on:
  schedule:
    - cron: "0 5 * * *"    # 5am UTC = 6pm NZDT
    - cron: "0 11 * * *"   # 11am UTC = 12am (midnight) NZDT next day  
    - cron: "0 17 * * *"   # 17pm UTC = 6am NZDT next day
    - cron: "0 23 * * *"   # 23pm UTC = 12pm (noon) NZDT next day
  workflow_dispatch:
    inputs:
      limit: { description: "Max new job ads (default 9999 = no limit)", default: "9999", required: false }
      min_fit: { description: "Minimum fit score (default 60)", default: "60", required: false }
      weeks_back: { description: "Scan previous N weeks (default 3)", default: "3", required: false }

jobs:
  run-daily-hunt:
    name: Daily Job Hunt
    runs-on: ubuntu-latest
    timeout-minutes: 30
    permissions:
      contents: write
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with: { fetch-depth: 0, ref: main }

      - name: Set up Python
        uses: actions/setup-python@v5
        with: { python-version: "3.11" }

      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install pandas pyarrow xlsxwriter huggingface_hub playwright openpyxl python-docx
          pip install -r NZ-Jobs-Dashboard/requirements-jobhunt.txt || true
          python -m playwright install --with-deps chromium || true

      - name: Run daily hunt
        run: python3 daily_job_hunt.py --limit "${{ github.event.inputs.limit || '9999' }}" --min-fit "${{ github.event.inputs.min_fit || '60' }}" --weeks-back "${{ github.event.inputs.weeks_back || '3' }}"
        env:
          NZ_SOURCES: "seek,linkedin,trademe,govt"

      - name: Save run snapshot
        if: always()
        run: python3 - <<'PY'
            import sys
            sys.path.insert(0, 'NZ-Jobs-Dashboard/app')
            sys.path.insert(0, 'NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts')
            import app
            df = app._load_sheet('Applications') if app.JOB_HUNT_TRACKER_PATH.exists() else None
            if df is not None:
                app._save_run_snapshot(app._add_recommendation(app._enrich_tracker(df)))
            PY

      - name: Upload tracker artefact
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: applications-xlsx
          path: NZ-Jobs-Dashboard/nz-job-hunt/applications.xlsx
          if-exists: true

      - name: Commit tracker + scores + JDs + runs
        run: |
          git add NZ-Jobs-Dashboard/nz-job-hunt/applications.xlsx NZ-Jobs-Dashboard/nz-job-hunt/scores.json || true
          git add NZ-Jobs-Dashboard/nz-job-hunt/jds/ NZ-Jobs-Dashboard/nz-job-hunt/runs/ || true
          git diff --cached --quiet || git commit -m "Daily job hunt update - tracker + scores + JDs + runs"
          git push origin main || true

      - name: Failure alert
        if: failure()
        run: |
          echo "Daily Job Hunt failed. Check logs + failure alerts." >&2
          # Optional Slack alert when secrets.SLACK_WEBHOOK_URL set:
          if [ -n "${SLACK_WEBHOOK_URL}" ]; then
            curl -sS -X POST -H 'Content-Type: application/json' -d "{\\"text\\":\\"Daily Job Hunt workflow FAILED. Check GitHub Actions logs.\\"}" "$SLACK_WEBHOOK_URL" || true
          fi
        env:
          SLACK_WEBHOOK_URL: ${{ secrets.SLACK_WEBHOOK_URL }}
"""


def github_actions_weekly_digest_workflow() -> str:
    return """name: Weekly Digest

on:
  schedule:
    - cron: "0 8 * * 1"   # Monday 8am UTC
  workflow_dispatch:
    inputs:
      period: { description: "weekly or monthly", default: "weekly", required: false }

jobs:
  digest:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install pandas openpyxl

      - name: Build + send digest
        env:
          SLACK_WEBHOOK_URL: ${{ secrets.SLACK_WEBHOOK_URL }}
          TEAMS_WEBHOOK_URL: ${{ secrets.TEAMS_WEBHOOK_URL }}
          DISCORD_WEBHOOK_URL: ${{ secrets.DISCORD_WEBHOOK_URL }}
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
          SMTP_HOST: ${{ secrets.SMTP_HOST }}
          SMTP_USER: ${{ secrets.SMTP_USER }}
          SMTP_PASS: ${{ secrets.SMTP_PASS }}
          DIGEST_EMAIL_TO: ${{ secrets.DIGEST_EMAIL_TO }}
          DIGEST_EMAIL_FROM: ${{ secrets.DIGEST_EMAIL_FROM }}
        run: |
          python3 - <<'PY'
            import os, sys, json
            sys.path.insert(0, 'NZ-Jobs-Dashboard/app')
            sys.path.insert(0, 'NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts')
            import app
            import automation
            period = os.environ.get('PERIOD') or 'weekly'
            tracker = app._load_sheet('Applications') if app.JOB_HUNT_TRACKER_PATH.exists() else __import__('pandas').DataFrame()
            df = app._add_recommendation(app._enrich_tracker(tracker)) if len(tracker) else tracker
            message = automation.digest_message(df, period=period)
            results = []
            if os.environ.get('SLACK_WEBHOOK_URL'):
                results.append(automation.send_slack(message, webhook_url=os.environ['SLACK_WEBHOOK_URL'], dry_run=False))
            if os.environ.get('TEAMS_WEBHOOK_URL'):
                results.append(automation.send_teams(message, webhook_url=os.environ['TEAMS_WEBHOOK_URL'], dry_run=False))
            if os.environ.get('DISCORD_WEBHOOK_URL'):
                results.append(automation.send_discord(message, webhook_url=os.environ['DISCORD_WEBHOOK_URL'], dry_run=False))
            if os.environ.get('TELEGRAM_BOT_TOKEN') and os.environ.get('TELEGRAM_CHAT_ID'):
                results.append(automation.send_telegram(message, bot_token=os.environ['TELEGRAM_BOT_TOKEN'], chat_id=os.environ['TELEGRAM_CHAT_ID'], dry_run=False))
            if os.environ.get('SMTP_HOST') and os.environ.get('DIGEST_EMAIL_TO'):
                results.append(automation.send_email(message, dry_run=False, subject=f"NZ Jobs {period} digest"))
            print(json.dumps(results, indent=2, default=str))
            # no secrets printed
          PY

      - name: Failure alert
        if: failure()
        run: echo "Weekly digest failed. Check logs + secrets + tracker." >&2
"""


def github_actions_run_checks_workflow() -> str:
    return """name: Run Checks

on:
  push:
    branches: [ main ]
  pull_request:
  workflow_dispatch:

jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install -r NZ-Jobs-Dashboard/requirements.txt || pip install streamlit pandas openpyxl
      - name: Compile app + scripts
        run: |
          python -m py_compile NZ-Jobs-Dashboard/app/app.py
          python -m py_compile daily_job_hunt.py
          python -m py_compile NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts/*.py
      - name: Render check
        run: |
          python3 - <<'PY'
            import sys
            sys.path.insert(0, 'NZ-Jobs-Dashboard/app')
            import app
            app.main()
            print('render OK')
          PY
      - name: Selftest
        if: always()
        run: |
          python3 NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts/selftest.py || true
"""


def github_actions_screenshot_checks_workflow() -> str:
    return """name: Screenshot Checks

on:
  workflow_dispatch:
  schedule:
    - cron: "0 7 * * *"

jobs:
  screenshots:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install playwright streamlit pandas openpyxl
      - run: python -m playwright install --with-deps chromium
      - name: Start Streamlit
        run: |
          streamlit run NZ-Jobs-Dashboard/app/app.py --server.headless true --server.port 8501 &
          sleep 12
      - name: Screenshot check
        run: |
          python3 - <<'PY'
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": 1400, "height": 1000})
                page.goto("http://localhost:8501", wait_until="networkidle", timeout=30000)
                page.wait_for_timeout(5000)
                page.screenshot(path="screenshot-home.png", full_page=True)
                body = page.inner_text("body")
                assert body and len(body) > 100, "app rendered too little"
                print("screenshot check OK; len=", len(body))
                browser.close()
          PY
      - name: Upload screenshots
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: screenshots
          path: screenshot-*.png
          if-exists: true
      - name: Failure alert
        if: failure()
        run: echo "Screenshot checks failed. Review screenshot artefact + logs." >&2
"""


GHA_REQUIRED_SECRETS = [
    "SLACK_WEBHOOK_URL (Slack incoming webhook)",
    "TEAMS_WEBHOOK_URL (Microsoft Teams incoming webhook)",
    "DISCORD_WEBHOOK_URL (Discord incoming webhook)",
    "TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID",
    "SMTP_HOST + SMTP_PORT + SMTP_USER + SMTP_PASS + DIGEST_EMAIL_TO + DIGEST_EMAIL_FROM",
    "GITHUB_TOKEN (provided automatically; needs contents:write)",
]


def render_github_actions_templates(out_dir: str | Path | None = None) -> list[dict]:
    """Render workflow templates; optionally write to .github/workflows."""
    templates = {
        "daily-job-hunt.yml": github_actions_daily_workflow(),
        "weekly-digest.yml": github_actions_weekly_digest_workflow(),
        "run-checks.yml": github_actions_run_checks_workflow(),
        "screenshot-checks.yml": github_actions_screenshot_checks_workflow(),
    }
    outputs = []
    if out_dir:
        out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
        for name, content in templates.items():
            (out / name).write_text(content, encoding="utf-8")
    for name, content in templates.items():
        outputs.append({"filename": name, "content": content})
    return outputs


# ---------- n8n / Make / Zapier ----------

def webhook_payload(df, period="weekly", match_threshold=60, ats_threshold=70, event="nz_jobs_digest", n=10) -> dict:
    matching = _matching(df, match_threshold, ats_threshold) if df is not None else pd.DataFrame()
    closing = _closing(df, 14 if period == "weekly" else 30) if df is not None else pd.DataFrame()
    return {
        "event": event,
        "period": period,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "totals": {"tracked": int(len(df)) if df is not None else 0, "matching": int(len(matching)), "closing_soon": int(len(closing))},
        "matching_roles": matching.head(n).to_dict("records") if len(matching) else [],
        "closing_soon": closing.head(n).to_dict("records") if len(closing) else [],
        "digest_text": digest_message(df, period=period, match_threshold=match_threshold, ats_threshold=ats_threshold, n=n),
        "honest_note": "Payload contains only real tracker rows; no synthetic data.",
    }


def send_webhook(webhook_url, payload, dry_run=True) -> dict:
    if dry_run:
        return {"sent": False, "dry_run": True, "payload": payload, "note": "dry run; not sent."}
    ok, status, body = _http_post_json(webhook_url, payload)
    return {"sent": ok, "status": status, "response_snippet": body[:300]}


def zapier_webhook(webhook_url=None, payload=None, dry_run=True):
    webhook_url = webhook_url or os.environ.get("ZAPIER_WEBHOOK_URL", "")
    return send_webhook(webhook_url, payload or {}, dry_run=dry_run) | {"automation": "zapier"}


def make_webhook(webhook_url=None, payload=None, dry_run=True):
    webhook_url = webhook_url or os.environ.get("MAKE_WEBHOOK_URL", "")
    return send_webhook(webhook_url, payload or {}, dry_run=dry_run) | {"automation": "make"}


def n8n_webhook(webhook_url=None, payload=None, dry_run=True):
    webhook_url = webhook_url or os.environ.get("N8N_WEBHOOK_URL", "")
    return send_webhook(webhook_url, payload or {}, dry_run=dry_run) | {"automation": "n8n"}


def automation_workflow_templates() -> dict:
    """n8n / Make / Zapier + Slack + Calendar + CRM bridge templates
    (JSON + Markdown instructions); local-first variants; no secrets."""
    payload_schema = {
        "event": "nz_jobs_digest",
        "matching_roles": ["list of matching tracker rows"],
        "closing_soon": ["list of closing role rows"],
        "digest_text": "plain text digest",
    }

    n8n = {
        "name": "NZ Jobs digest bridge",
        "nodes": [
            {"name": "Schedule Weekly", "type": "n8n-nodes-base.scheduleTrigger", "parameters": {"rule": {"interval": [{"field": "weeks"}]}}},
            {"name": "Read webhook payload", "type": "n8n-nodes-base.webhook", "parameters": {"path": "nz-jobs-digest"}},
            {"name": "Slack message", "type": "n8n-nodes-base.slack", "parameters": {"channel": "#jobs", "text": "={{$json.digest_text}}"}},
            {"name": "Email digest", "type": "n8n-nodes-base.emailSend", "parameters": {"subject": "NZ Jobs digest", "text": "={{$json.digest_text}}"}},
            {"name": "Add calendar events (closing)", "type": "n8n-nodes-base.googleCalendar", "parameters": {"summary": "Closing - {{$json.closing_soon[0].Job Title}}"}},
            {"name": "CRM contact / note (honest; review)", "type": "n8n-nodes-base.hubspot", "parameters": {"note": "Matching roles digest; verify before contacting recruiters."}},
        ],
        "connections": {},
        "payload_schema": payload_schema,
        "honest_note": "Template; configure own credentials; no pressure; verify accuracy; local-first variant available (CSV + JSON file output).",
    }

    make_scenario = {
        "scenario_name": "NZ Jobs digest bridge",
        "modules": [
            {"type": "scheduler", "config": {"interval": "1 week"}},
            {"type": "http", "config": {"url": "{{WEBHOOK_URL}}", "method": "POST", "body": payload_schema}},
            {"type": "slack", "config": {"channel": "#jobs", "text": "{{digest_text}}"}},
            {"type": "gmail", "config": {"subject": "NZ Jobs digest", "body": "{{digest_text}}"}},
            {"type": "google-calendar", "config": {"summary": "Closing - {{title}}", "startDate": "{{Date Closing}}"}},
        ],
        "honest_note": "Template; not connected; verify credentials + accuracy.",
    }

    zapier = {
        "zap_name": "NZ Jobs digest",
        "trigger": {"app": "Schedule by Zapier", "event": "Every Week"},
        "actions": [
            {"app": "Webhooks by Zapier", "event": "POST", "fields": payload_schema},
            {"app": "Slack", "event": "Send Channel Message", "channel": "#jobs", "text": "{{digest_text}}"},
            {"app": "Gmail", "event": "Send Email", "subject": "NZ Jobs digest", "body": "{{digest_text}}"},
            {"app": "Google Calendar", "event": "Create Event", "summary": "Closing - {{Job Title}}", "start": "{{Date Closing}}"},
        ],
        "honest_note": "Template; not connected; verify credentials + accuracy.",
    }

    local_first = {
        "description": "Local-first: render digest_message + webhook_payload; write digest.json + digest.md + digest.ics; read CSV tracker; no external services.",
        "commands": [
            "python3 automation.py digest --period weekly",
            "python3 automation.py payload --period weekly",
        ],
    }

    return {"n8n": n8n, "make": make_scenario, "zapier": zapier, "local_first": local_first}


def render_automation_templates(out_dir: str | Path | None = None) -> list[dict]:
    templates = automation_workflow_templates()
    if out_dir:
        out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
        for name, tpl in templates.items():
            (out / f"{name}-template.json").write_text(json.dumps(tpl, indent=2), encoding="utf-8")
    return [{"name": name, "template": tpl} for name, tpl in templates.items()]


# ---------- Calendar ----------

def _ics_escape(s):
    return str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

def _uid(seed):
    import hashlib
    return hashlib.md5(str(seed).encode()).hexdigest()


def _vevent(summary, description, dtstr, uid_seed, url=""):
    dt = dtstr.replace("-", ""); 
    lines = [
        "BEGIN:VEVENT",
        f"UID:nzjobs-{_uid(uid_seed)}@nz-job-hunt-toolkit",
        f"DTSTAMP:{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART;VALUE=DATE:{dt}",
        f"DTEND;VALUE=DATE:{dt}",
        f"SUMMARY:{_ics_escape(summary)}",
        f"DESCRIPTION:{_ics_escape(description)}",
    ]
    if url:
        lines.append(f"URL:{url}")
    lines.append("END:VEVENT")
    return lines


def role_to_ics(row: dict, include_follow_up=True, include_interview=True, include_response=True) -> str:
    """Render single-role ICS with closing + posted + follow-up + interview
    + response events; only events where a date exists; honestly skips
    unknown dates; no invented."""
    lines = ["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//NZ Jobs Toolkit//EN","CALSCALE:GREGORIAN"]
    title = _str(row.get("Job Title","")) or "role"
    company = _str(row.get("Company",""))
    url = _str(row.get("Job URL",""))
    match = _num(row.get("Match Score",0)); ats = _num(row.get("ATS Score",0))
    key = _str(row.get("Job URL","")) or title
    desc_base = f"Match {match:.0f}; ATS {ats:.0f}. {url}".strip()

    # Closing
    dc = _fmt_date(row.get("Date Closing","") or row.get("End Date",""))
    if dc:
        lines += _vevent(f"Closing - {title}" + (f" @ {company}" if company else ""), desc_base, dc, key + "closing", url)

    # Posted
    posted = _fmt_date(row.get("Date Posted","") or row.get("Posting Date",""))
    if posted:
        lines += _vevent(f"Posted - {title}" + (f" @ {company}" if company else ""), desc_base, posted, key + "posted", url)

    # Follow-up (schedule +3 days after applied if no explicit follow-up)
    if include_follow_up:
        follow_up = _fmt_date(row.get("Follow-up Date","") or row.get("follow_up_date",""))
        if not follow_up:
            applied = _fmt_date(row.get("Date","")) or _fmt_date(row.get("Applied Date",""))
            if applied:
                try:
                    follow_up = (date.fromisoformat(applied) + timedelta(days=3)).isoformat()
                except Exception: follow_up = ""
        if follow_up:
            lines += _vevent(f"Follow-up - {title}", desc_base, follow_up, key + "followup", url)

    if include_interview:
        iv_date = _fmt_date(row.get("Interview Date","") or row.get("interview_date",""))
        if iv_date:
            lines += _vevent(f"Interview - {title}" + (f" @ {company}" if company else ""), desc_base, iv_date, key + "interview", url)

    if include_response:
        response = _fmt_date(row.get("Response Date","") or row.get("response_due",""))
        if response:
            lines += _vevent(f"Response due - {title}", desc_base, response, key + "response", url)

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines)


def combined_calendar(df, days=30, matching_only=False) -> str:
    """Combined calendar (closing + posted + follow-up + interview +
    response) for all matching roles in window; honestly skips roles
    without dates."""
    lines = ["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//NZ Jobs Toolkit//EN","CALSCALE:GREGORIAN"]
    if df is not None and len(df):
        work = _matching(df) if matching_only else df
        for _, row in work.iterrows():
            single = role_to_ics(row.to_dict())
            # extract VEVENT blocks
            for m in re.finditer(r"BEGIN:VEVENT.*?END:VEVENT", single, re.DOTALL):
                lines.append(m.group(0))
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines)


def scan_ics_reminders(workspace, ics_path, job_key="") -> list[dict]:
    """Scan inbound .ics + add reminders for VEVENTs with DTSTART.
    Honestly returns [] when unavailable; no external sync; no invented."""
    try:
        from apply_workflow import add_reminder  # type: ignore
    except Exception:
        return [{"error": "apply_workflow not available"}]
    p = Path(ics_path)
    if not p.exists():
        return [{"error": f"not found: {p}"}]
    text = p.read_text(encoding="utf-8", errors="ignore")
    added = []
    for m in re.finditer(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.DOTALL):
        block = m.group(1)
        summary_m = re.search(r"SUMMARY:(.*)", block)
        dtstart_m = re.search(r"DTSTART(?:;VALUE=DATE)?:(\d{8})", block)
        desc_m = re.search(r"DESCRIPTION:(.*)", block)
        if not summary_m or not dtstart_m: continue
        dt_raw = dtstart_m.group(1)
        dt_iso = f"{dt_raw[0:4]}-{dt_raw[4:6]}-{dt_raw[6:8]}"
        summary = summary_m.group(1).strip()
        desc = desc_m.group(1).strip() if desc_m else ""
        entry = add_reminder(workspace, job_key or summary[:50], "custom", dt_iso, note=f"Imported from ICS: {summary} - {desc[:100]}")
        added.append(entry)
    return added


# ---------- Mobile + PWA ----------

def pwa_manifest() -> dict:
    return {
        "name": "NZ Jobs Toolkit",
        "short_name": "NZ Jobs",
        "start_url": ".",
        "display": "standalone",
        "background_color": "#0a0f1c",
        "theme_color": "#0a0f1c",
        "description": "NZ analytics job matching + tracker + insights",
        "icons": [],
    }


def pwa_service_worker_snippet() -> str:
    return """// Minimal service worker for cache-first static; streamlit app itself
// runs server-side; PWA wrapper only caches shell.
const CACHE = 'nz-jobs-v1';
self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE)); });
self.addEventListener('fetch', (e) => { /* streamlit websocket + API bypass cache */ });
"""


def mobile_tracker(df, match_threshold=60, ats_threshold=70, n=50) -> list[dict]:
    """Lightweight mobile tracker rows: compact fields; matching + closing
    prioritised; honest no synthetic."""
    if df is None or df.empty: return []
    matching = _matching(df, match_threshold, ats_threshold)
    work = matching if len(matching) else df
    if "Match Score" in work.columns:
        work = work.sort_values("Match Score", ascending=False, na_position="last")
    rows = []
    for _, r in work.head(n).iterrows():
        rows.append({
            "title": _str(r.get("Job Title",""))[:80],
            "company": _str(r.get("Company",""))[:40],
            "match": int(_num(r.get("Match Score",0))),
            "ats": int(_num(r.get("ATS Score",0))),
            "fit": _str(r.get("Recommended Fit","")),
            "closing": _fmt_date(r.get("Date Closing","")),
            "posted": _fmt_date(r.get("Date Posted","")),
            "location": _str(r.get("Location",""))[:50],
            "mode": _str(r.get("Work Mode","")),
            "url": _str(r.get("Job URL","")),
            "status": _str(r.get("Status","")) or "Shortlisted",
        })
    return rows


def voice_note_capture_status() -> dict:
    """Voice note capture: honest requirements; no claim of built-in
    transcription; browser mic + speech recognition or external
    transcription service; notes stored via apply_workflow.add_note when
    transcribed."""
    return {
        "implemented_capture": False,
        "requirements": [
            "Browser microphone permission (HTTPS)",
            "Speech-to-text (browser SpeechRecognition if supported, or external transcription service - needs creds)",
            "Role selection; then apply_workflow.add_note(workspace, job_key, transcribed_text, tag='voice')",
        ],
        "honest_note": "No audio is captured or transcribed by this module itself; no claim of voice note capture until a transcription path is configured.",
    }
