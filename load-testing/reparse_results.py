#!/usr/bin/env python3
"""Re-read the raw ab output of every recorded test and refresh the ab-derived
columns of results/experiments.csv (after a parser change). Nothing is re-measured:
the values come from the untouched files in results/raw/<run_id>/<config_id>.txt.

Usage: python3 load-testing/reparse_results.py [results/experiments.csv]
A copy of the previous file is kept as experiments.before_reparse.csv
"""
import csv
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from parse_ab import parse  # noqa: E402
from record_result import COLUMNS  # noqa: E402

AB_KEYS = ["requests_completed", "failed_requests", "non_2xx", "failed_ab_reported", "failed_connect",
           "failed_receive", "failed_length", "failed_exceptions", "duration_s", "rps", "time_per_request_ms",
           "time_per_request_all_ms", "p50_ms", "p90_ms", "p95_ms", "p99_ms", "max_ms", "concurrency"]


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "results", "experiments.csv")
    path = os.path.abspath(path)
    raw_root = os.path.join(os.path.dirname(path), "raw")
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    backup = path.replace(".csv", ".before_reparse.csv")
    if not os.path.exists(backup):
        shutil.copyfile(path, backup)
    for r in rows:
        f = os.path.join(raw_root, r["run_id"], r["config_id"] + ".txt")
        if not os.path.exists(f):
            print(f"skip {r['config_id']}: {f} not found")
            continue
        with open(f, encoding="utf-8", errors="replace") as fh:
            ab = parse(fh.read())
        before = r.get("failed_requests")
        for k in AB_KEYS:
            if k in ab:
                r[k] = ab[k]
        print(f"{r['config_id']:<48} completed={ab['requests_completed']:<6} ab_failed={ab['failed_ab_reported']:<9} "
              f"(length={ab['failed_length']}, exceptions={ab['failed_exceptions']}) -> real failed={ab['failed_requests']} "
              f"non-2xx={ab['non_2xx']}   [was {before}]")
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in COLUMNS})
    print(f"updated {path} (previous version: {backup})")


if __name__ == "__main__":
    main()
