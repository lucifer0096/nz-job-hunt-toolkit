#!/usr/bin/env python3
"""Build the ready-to-install bookmarklet URL from bookmarklet.js (issue #5).

Usage:
    python3 NZ-Jobs-Dashboard/scripts/build_bookmarklet.py
    python3 NZ-Jobs-Dashboard/scripts/build_bookmarklet.py --check

Writes NZ-Jobs-Dashboard/bookmarklet.url.txt (a single javascript: URL).
User-initiated single-listing capture only; no bulk scraping.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import quote

PROJECT_DIR = Path(__file__).resolve().parents[1]
SOURCE = PROJECT_DIR / "bookmarklet.js"
OUTPUT = PROJECT_DIR / "bookmarklet.url.txt"


def compact_source(source: str) -> str:
    text = re.sub(r"^\s*/\*.*?\*/\s*", "", source, count=1, flags=re.S)
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        lines.append(stripped)
    return "\n".join(lines)


def build_url(source_path: Path = SOURCE) -> str:
    code = compact_source(source_path.read_text(encoding="utf-8"))
    return "javascript:" + quote(code, safe="!$&'()*+,-./:;=?@_~")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify committed URL matches bookmarklet.js")
    args = parser.parse_args(argv)
    url = build_url()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8").strip() != url:
            print("bookmarklet.url.txt is out of date; run build_bookmarklet.py", file=sys.stderr)
            return 1
        print(f"bookmarklet URL OK ({len(url)} chars)")
        return 0
    OUTPUT.write_text(url + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT} ({len(url)} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
