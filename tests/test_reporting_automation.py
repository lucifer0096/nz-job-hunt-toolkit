"""Reporting + automation + quality tests."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "NZ-Jobs-Dashboard/.opencode/skills/nz-job-hunt/scripts"))

import reporting as r  # noqa
import automation as a  # noqa
import quality_privacy as q  # noqa
import pandas as pd  # noqa

DF = pd.DataFrame([
    {"Company":"Acme","Job Title":"Data Analyst","Match Score":85,"ATS Score":80,"Recommended Fit":"Apply","Source":"seek","Location":"Auckland","Work Mode":"Hybrid","Job Type":"Full-time","Status":"Shortlisted","Date Posted":"2026-12-01","Date Closing":"2026-12-20","Seniority Level":"intermediate","Salary Min":80000,"Salary Max":100000,"Match Skills":"SQL, Python","Missing Skills":"Snowflake","Job URL":"x/1","Notes":""},
    {"Company":"Beta","Job Title":"Business Analyst","Match Score":75,"ATS Score":72,"Recommended Fit":"Consider","Source":"linkedin","Location":"Wellington","Work Mode":"Remote","Status":"Submitted","Date Posted":"2026-12-02","Date Closing":"2026-12-15","Seniority Level":"senior","Match Skills":"SQL","Missing Skills":"X","Job URL":"x/2","Notes":""},
    {"Company":"Gamma","Job Title":"Reporting Analyst","Match Score":90,"ATS Score":88,"Recommended Fit":"Apply","Source":"seek","Location":"Auckland","Work Mode":"On-site","Status":"Interview","Date Posted":"2026-12-01","Seniority Level":"intermediate","Match Skills":"Power BI","Missing Skills":"","Job URL":"x/3","Notes":""},
    {"Company":"X","Job Title":"Other","Match Score":40,"ATS Score":50,"Recommended Fit":"Skip","Source":"govt","Location":"Hamilton","Status":"Skipped","Date Posted":"2026-11-01","Match Skills":"","Missing Skills":"X","Job URL":"x/4"},
])


class TestReporting(unittest.TestCase):
    def test_digest(self):
        d = r.digest(DF, period="weekly", workspace=None)
        self.assertTrue(d["available"]); self.assertEqual(d["matching_total"], 3); self.assertIn("pipeline_health", d); self.assertIn("what_changed", d); self.assertIn("score_trends", d)
        md = r.render_digest_markdown(d); self.assertIn("digest", md.lower())

    def test_source_performance(self):
        src = r.source_performance(DF); seek = [s for s in src if s["source"] == "seek"][0]
        self.assertEqual(seek["roles"], 2); self.assertEqual(seek["matching"], 2); self.assertIn("response_rate", seek)

    def test_company_insights(self):
        ci = r.company_insights(DF); self.assertTrue(ci["available"]); self.assertIn("repeat_employers", ci); self.assertIn("hiring_velocity", ci); self.assertIn("salary", ci); self.assertEqual(ci["nz_presence_count"] >= 1, True); self.assertEqual(ci["industry"], [])  # honest

    def test_dashboards(self):
        self.assertTrue(r.location_dashboard(DF)); self.assertTrue(r.work_mode_dashboard(DF)); self.assertTrue(r.seniority_dashboard(DF)); self.assertTrue(r.salary_dashboard(DF)["available"])

    def test_market_trends(self):
        mt = r.market_trends(DF, None); self.assertTrue(mt["title_trends"]); self.assertTrue(mt["skill_trends"]); self.assertIn("note", mt)


class TestAutomation(unittest.TestCase):
    def test_digest_message(self):
        msg = a.digest_message(DF); self.assertIn("matching", msg.lower()); self.assertIn("Data Analyst", msg); self.assertIn("no synthetic", msg.lower())

    def test_notifications_dry_run(self):
        for ch in ["slack","teams","discord","telegram","email"]:
            result = a.send_notification(ch, "test", dry_run=True); self.assertFalse(result.get("sent")); self.assertTrue(result.get("dry_run"))
        self.assertFalse(a.send_slack("x", webhook_url="https://x", dry_run=True)["sent"])

    def test_webhook_payload(self):
        p = a.webhook_payload(DF); self.assertEqual(p["totals"]["matching"], 3); self.assertIn("matching_roles", p); self.assertIn("honest_note", p)
        self.assertIn("automation", a.zapier_webhook(payload=p, dry_run=True))
        self.assertIn("automation", a.make_webhook(payload=p, dry_run=True))
        self.assertIn("automation", a.n8n_webhook(payload=p, dry_run=True))

    def test_github_actions_templates(self):
        rendered = a.render_github_actions_templates(out_dir=None); names = [t["filename"] for t in rendered]
        self.assertIn("daily-job-hunt.yml", names); self.assertIn("weekly-digest.yml", names); self.assertIn("run-checks.yml", names); self.assertIn("screenshot-checks.yml", names)
        self.assertTrue(a.GHA_REQUIRED_SECRETS)

    def test_bridge_templates(self):
        t = a.automation_workflow_templates(); self.assertIn("n8n", t); self.assertIn("make", t); self.assertIn("zapier", t); self.assertIn("local_first", t)

    def test_calendar(self):
        single = a.role_to_ics(DF.iloc[0].to_dict()); self.assertIn("BEGIN:VCALENDAR", single); self.assertIn("Closing - Data Analyst", single); self.assertIn("DTSTART;VALUE=DATE:20261220", single)
        combined = a.combined_calendar(DF); self.assertIn("BEGIN:VEVENT", combined)
        self.assertNotIn("DTSTART;VALUE=DATE:20251225", combined)  # no invented date

    def test_pwa_mobile(self):
        m = a.pwa_manifest(); self.assertEqual(m["display"], "standalone"); self.assertIn("service worker", a.pwa_service_worker_snippet().lower())
        rows = a.mobile_tracker(DF); self.assertTrue(rows); self.assertIn("match", rows[0])
        v = a.voice_note_capture_status(); self.assertFalse(v["implemented_capture"])  # honest


class TestQualityPrivacy(unittest.TestCase):
    def test_pii(self):
        findings = q.scan_pii("email me at test@example.com or call +64 290 123 4567")
        kinds = {f["kind"] for f in findings}; self.assertIn("email", kinds); self.assertIn("phone_nz", kinds); self.assertNotIn("test@example.com", json.dumps(findings))  # masked

    def test_secrets_masked(self):
        findings = q.scan_secrets("slack https://hooks.slack.com/services/AAA/BBB/CCC")
        self.assertTrue(findings); self.assertNotIn("CCC", json.dumps(findings))

    def test_retry(self):
        calls = {"n": 0}
        def flaky(_n):
            calls["n"] += 1
            if calls["n"] < 3: raise Exception("x")
            return 1
        self.assertEqual(q.retry_call(flaky, retries=5, sleep=False), 1)

    def test_rate_limiter(self):
        rl = q.RateLimiter(min_interval_seconds=0.01); rl.wait(); rl.wait()  # no error

    def test_stale_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x"; p.write_text("x"); p.touch()
            s = q.stale_cache_guard(p, max_age_days=3); self.assertFalse(s["stale"]); self.assertTrue(s["exists"])

    def test_schema(self):
        req = q.TRACKER_REQUIRED_COLUMNS; self.assertIn("Match Score", req); self.assertIn("ATS Score", req); self.assertIn("Date Posted", req); self.assertIn("Date Closing", req); self.assertIn("Company", req); self.assertIn("Job Title", req)
        v = q.validate_score_schema({k: "" for k in q.SCORE_REQUIRED_KEYS}); self.assertFalse(v["ok"])  # components empty but keys present? honestly false due components
        # properly
        comp = {k: 0 for k in q.SCORE_COMPONENTS_REQUIRED}
        v2 = q.validate_score_schema({k: (comp if k == "components" else "") for k in q.SCORE_REQUIRED_KEYS}); self.assertTrue(v2["ok"])

    def test_rendered_with_api_fallback(self):
        r1 = q.rendered_with_api_fallback("u", rendered_fn=lambda u: {"x":1}); self.assertEqual(r1["mode"], "rendered")
        r2 = q.rendered_with_api_fallback("u", rendered_fn=lambda u: None, api_fn=lambda u: {"x":1}); self.assertEqual(r2["mode"], "api")
        r3 = q.rendered_with_api_fallback("u", rendered_fn=lambda u: None); self.assertFalse(r3["ok"])

    def test_source_health(self):
        hc = q.source_health_checks({"seek": {"label":"SEEK","status":"active"}}, canary=False); self.assertEqual(len(hc), 1); self.assertEqual(hc[0]["source"], "seek")

    def test_repo_hygiene(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = q.write_repo_hygiene(tmp); names = [o["written"] for o in out]; self.assertTrue(any(x.endswith(".env.example") for x in names)); self.assertTrue(any(x.endswith("RUNBOOK.md") for x in names))

    def test_data_retention_export_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.txt"; p.write_text("x")
            info = q.data_retention(tmp); self.assertGreaterEqual(info["n_files"], 1)
            out = Path(tmp) / "inventory.json"; q.export_data(tmp, out); self.assertTrue(out.exists())
            r = q.delete_data(tmp, patterns=["x.txt"], confirm=False); self.assertEqual(r["deleted"], [])
            r2 = q.delete_data(tmp, patterns=["x.txt"], confirm=True); self.assertTrue(any("x.txt" in x for x in r2["deleted"]))
