#!/usr/bin/env python3
"""Local-only intake endpoint for the JD capture bookmarklet (issue #5).

Listens on loopback (default http://127.0.0.1:8765) and accepts a single job
listing captured by the user's bookmarklet click:

    POST /intake  {"title","company","location","source","url","text"}

It reuses discovery.apply_link() to score against the local profile, save the
JD under workspace/jds/ and add the role to the local tracker (nothing is
auto-deleted; the user decides later). Loopback only by default; no request
bodies or CV/JD text are logged; no external network calls; no bulk scraping.

Run:
    python3 NZ-Jobs-Dashboard/scripts/jd_intake_server.py
    python3 NZ-Jobs-Dashboard/scripts/jd_intake_server.py --port 8765 --workspace /path/to/nz-job-hunt
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = PROJECT_DIR.parent
SCRIPTS_DIR = PROJECT_DIR / ".opencode" / "skills" / "nz-job-hunt" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

MAX_BODY_BYTES = 1_000_000
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _default_workspace() -> Path:
    env = os.environ.get("NZ_JOB_HUNT_WORKSPACE")
    if env:
        return Path(env)
    return PROJECT_DIR / "nz-job-hunt"


def _cors_headers(handler) -> None:
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.send_header("Access-Control-Max-Age", "600")


def make_handler(workspace: Path, profile_path: Path | None = None):
    workspace = Path(workspace)
    profile = Path(profile_path) if profile_path else workspace / "profile.json"

    class IntakeHandler(BaseHTTPRequestHandler):
        server_version = "NZJobHuntIntake/1.0"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # noqa: N802
            # Silent by default: never log request bodies, JD text or CV text.
            return

        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._cors()
            self.end_headers()
            self.wfile.write(body)

        def _cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "600")

        def do_OPTIONS(self):  # noqa: N802
            self.send_response(204)
            self._cors()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):  # noqa: N802
            if self.path.split("?", 1)[0] == "/health":
                self._send_json(200, {
                    "ok": True,
                    "service": "nz-job-hunt-intake",
                    "workspace": str(workspace),
                    "profile_present": profile.exists(),
                    "note": "Local-only intake endpoint. No request logging.",
                })
            else:
                self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self):  # noqa: N802
            if self.path.split("?", 1)[0] != "/intake":
                self._send_json(404, {"ok": False, "error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError:
                self._send_json(400, {"ok": False, "error": "invalid Content-Length"})
                return
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_json(413 if length > MAX_BODY_BYTES else 400, {
                    "ok": False,
                    "error": "request body must be 1 byte to 1 MB of JSON",
                })
                return
            try:
                raw = self.rfile.read(length)
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(400, {"ok": False, "error": "invalid JSON body"})
                return
            if not isinstance(payload, dict):
                self._send_json(400, {"ok": False, "error": "JSON object required"})
                return
            text = str(payload.get("text") or "").strip()
            if len(text) < 20:
                self._send_json(400, {"ok": False, "error": "job description text is empty or too short"})
                return
            if not profile.exists():
                self._send_json(409, {
                    "ok": False,
                    "error": f"profile.json not found at {profile}; create your local profile first",
                })
                return
            try:
                import discovery  # type: ignore

                result = discovery.apply_link(
                    workspace,
                    url=str(payload.get("url") or "").strip(),
                    jd_text=text,
                    title=str(payload.get("title") or "").strip(),
                    company=str(payload.get("company") or "").strip(),
                    location=str(payload.get("location") or "").strip(),
                    source=str(payload.get("source") or "web").strip() or "web",
                    profile_path=profile,
                    fetch_rendered=False,
                    min_fit=0,
                )
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": f"intake failed: {exc}"})
                return
            if not result.get("ok"):
                self._send_json(422, {"ok": False, "error": result.get("error", "could not score JD")})
                return
            scoring = result.get("scoring", {}) or {}
            self._send_json(200, {
                "ok": True,
                "added": bool(result.get("added")),
                "add_error": result.get("add_error", ""),
                "fit_score": scoring.get("fit_score"),
                "ats_score": scoring.get("ats_score"),
                "band": scoring.get("band"),
                "scam_flags": scoring.get("scam_flags", []),
                "scam_reasons": scoring.get("scam_reasons", []),
                "note": "Saved locally (jds/) and scored against your profile. Heuristic flags are informational; nothing is deleted.",
            })

    return IntakeHandler


def create_server(
    workspace: Path | str | None = None,
    profile_path: Path | str | None = None,
    host: str = "127.0.0.1",
    port: int = 8765,
    allow_non_loopback: bool = False,
) -> ThreadingHTTPServer:
    if host not in LOOPBACK_HOSTS and not allow_non_loopback:
        raise ValueError(
            f"refusing to bind non-loopback host {host!r}; use --allow-non-loopback only if you understand the risk"
        )
    ws = Path(workspace) if workspace else _default_workspace()
    handler = make_handler(ws, Path(profile_path) if profile_path else None)
    return ThreadingHTTPServer((host, int(port)), handler)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Local JD capture intake server (bookmarklet)")
    parser.add_argument("--host", default="127.0.0.1", help="loopback host to bind (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="port (default 8765)")
    parser.add_argument("--workspace", default="", help="nz-job-hunt workspace (default NZ-Jobs-Dashboard/nz-job-hunt)")
    parser.add_argument("--profile", default="", help="profile.json path (default <workspace>/profile.json)")
    parser.add_argument("--allow-non-loopback", action="store_true", help="allow binding a non-loopback address (not recommended)")
    args = parser.parse_args(argv)
    try:
        server = create_server(
            workspace=args.workspace or None,
            profile_path=args.profile or None,
            host=args.host,
            port=args.port,
            allow_non_loopback=args.allow_non_loopback,
        )
    except Exception as exc:
        print(f"Could not start intake server: {exc}", file=sys.stderr)
        return 1
    host, port = server.server_address[:2]
    print(f"JD intake server listening on http://{host}:{port}/intake (loopback, local-only)")
    print("Click the JD Capture bookmarklet on a single job listing; Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
