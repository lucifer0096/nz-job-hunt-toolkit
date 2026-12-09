#!/usr/bin/env python3
"""Weekly + monthly digest + notifications (Section 6)."""
import os, sys, json
sys.path.insert(0, 'NZ-Jobs-Dashboard/app')
sys.path.insert(0, 'NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts')
import app
import automation
import pandas as pd

period = os.environ.get('PERIOD') or 'weekly'
tracker = app._load_sheet('Applications') if app.JOB_HUNT_TRACKER_PATH.exists() else pd.DataFrame()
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
