"""Fetch JD files for apply URLs that do not have one yet.

Used by the daily CI workflow (and runnable locally) to complete the JD
harvest for the parquet's apply URLs. LinkedIn aggressively rate-limits
(~429), so URLs are fetched one at a time with a delay between requests.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd


def existing_urls(out_dir: Path) -> set[str]:
    urls: set[str] = set()
    if not out_dir.is_dir():
        return urls
    for f in out_dir.glob('*.json'):
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
        except Exception:
            continue
        u = d.get('url')
        if u:
            urls.add(u.strip().rstrip('/'))
    return urls


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--parquet', default='NZ-Jobs-Dashboard/data/silver/nz_master.parquet')
    ap.add_argument('--out-dir', default='NZ-Jobs-Dashboard/nz-job-hunt/jds')
    ap.add_argument('--sleep', type=float, default=10.0,
                    help='seconds to wait between LinkedIn requests')
    args = ap.parse_args(argv)

    parquet = Path(args.parquet)
    out_dir = Path(args.out_dir)
    df = pd.read_parquet(parquet)
    urls = [u for u in df['apply_url'].dropna().unique() if u]
    have = existing_urls(out_dir)
    missing = [u for u in urls if u not in have]
    fetch_py = Path(__file__).resolve().parent / 'fetch_jd.py'
    for u in missing:
        print(f'Fetching JD: {u}', flush=True)
        subprocess.run([sys.executable, str(fetch_py), '--url', u,
                        '--out-dir', str(out_dir)], capture_output=True, text=True)
        time.sleep(args.sleep)
    print(f'Done. Checked {len(missing)} URLs, {len(missing)} attempted.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
