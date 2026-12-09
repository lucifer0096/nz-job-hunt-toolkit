#!/usr/bin/env python3
"""Save a run snapshot for score trends (Section 5)."""
import sys
sys.path.insert(0, 'NZ-Jobs-Dashboard/app')
sys.path.insert(0, 'NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts')
try:
    import app
    if app.JOB_HUNT_TRACKER_PATH.exists():
        tracker_df = app._load_sheet('Applications')
        if len(tracker_df):
            app._save_run_snapshot(app._add_recommendation(app._enrich_tracker(tracker_df)))
except Exception as e:
    print('snapshot save skipped:', e)
