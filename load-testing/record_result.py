#!/usr/bin/env python3
"""Combine one test run's measurements into a row of results/experiments.csv.

Inputs (all produced by run_experiments.sh during the run):
  --ab        raw ab output file
  --samples   resource_samples.csv (kubectl top, every few seconds)
  --prom      JSON from prom_window.py (may be "{}")
  plus the configuration that was applied to the Deployment.
Every number in the output row comes from one of these measured inputs.
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from parse_ab import parse  # noqa: E402

COLUMNS = [
    "run_id", "experiment", "config_id", "start_epoch", "end_epoch", "replicas",
    "cpu_request_m", "cpu_limit_m", "mem_request_mi", "mem_limit_mi",
    "work_path", "concurrency", "test_duration_target_s", "ab_mode",
    "requests_completed", "failed_requests", "non_2xx",
    "failed_ab_reported", "failed_connect", "failed_receive", "failed_length", "failed_exceptions", "duration_s", "rps",
    "time_per_request_ms", "time_per_request_all_ms",
    "p50_ms", "p90_ms", "p95_ms", "p99_ms", "max_ms",
    "top_samples", "cpu_avg_m_per_pod", "cpu_max_m_per_pod", "mem_avg_mi_per_pod", "mem_max_mi_per_pod",
    "prom_cpu_avg_m_per_pod", "prom_cpu_max_m_per_pod", "prom_mem_avg_mi_per_pod", "prom_mem_max_mi_per_pod",
    "prom_throttled_pct", "prom_server_p95_ms",
    "node_cpu_allocatable_m", "node_mem_allocatable_mi", "restarts_during_test",
]


def parse_cpu(value: str) -> float:
    value = str(value).strip()
    if value.endswith("m"):
        return float(value[:-1])
    if value.endswith("n"):
        return float(value[:-1]) / 1e6
    return float(value) * 1000


def parse_mem_mi(value: str) -> float:
    value = str(value).strip()
    units = {"Ki": 1 / 1024, "Mi": 1, "Gi": 1024, "Ti": 1024 * 1024,
             "K": 1000 / 1048576, "M": 1e6 / 1048576, "G": 1e9 / 1048576}
    for suffix in sorted(units, key=len, reverse=True):
        if value.endswith(suffix):
            return float(value[: -len(suffix)]) * units[suffix]
    return float(value) / 1048576  # plain bytes


def sample_stats(path, config_id, start, end):
    """Per-pod averages from kubectl-top samples taken inside [start, end]."""
    per_pod_cpu, per_pod_mem = {}, {}
    if not os.path.exists(path):
        return {"top_samples": 0}
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            if r["config_id"] != config_id or not (start <= float(r["epoch"]) <= end):
                continue
            per_pod_cpu.setdefault(r["pod"], []).append(float(r["cpu_m"]))
            per_pod_mem.setdefault(r["pod"], []).append(float(r["mem_mi"]))
    n = sum(len(v) for v in per_pod_cpu.values())
    if n == 0:
        return {"top_samples": 0}

    def avg_of_means(d):
        means = [sum(v) / len(v) for v in d.values()]
        return round(sum(means) / len(means), 2)

    return {
        "top_samples": n,
        "cpu_avg_m_per_pod": avg_of_means(per_pod_cpu),
        "cpu_max_m_per_pod": max(max(v) for v in per_pod_cpu.values()),
        "mem_avg_mi_per_pod": avg_of_means(per_pod_mem),
        "mem_max_mi_per_pod": max(max(v) for v in per_pod_mem.values()),
    }


def main():
    ap = argparse.ArgumentParser()
    for name in ("run-id", "experiment", "config-id", "ab", "samples", "prom", "out", "work-path", "ab-mode",
                 "cpu-request", "cpu-limit", "mem-request", "mem-limit", "node-cpu", "node-mem"):
        ap.add_argument(f"--{name}", required=True)
    for name in ("start", "end"):
        ap.add_argument(f"--{name}", type=float, required=True)
    ap.add_argument("--replicas", type=int, required=True)
    ap.add_argument("--duration", type=int, required=True)
    ap.add_argument("--restarts", type=int, default=0)
    a = ap.parse_args()

    with open(a.ab, encoding="utf-8", errors="replace") as fh:
        ab = parse(fh.read())
    try:
        with open(a.prom) as fh:
            prom = json.load(fh)
    except (OSError, ValueError):
        prom = {}

    row = {
        "run_id": a.run_id, "experiment": a.experiment, "config_id": a.config_id,
        "start_epoch": int(a.start), "end_epoch": int(a.end), "replicas": a.replicas,
        "cpu_request_m": parse_cpu(a.cpu_request), "cpu_limit_m": parse_cpu(a.cpu_limit),
        "mem_request_mi": round(parse_mem_mi(a.mem_request), 1), "mem_limit_mi": round(parse_mem_mi(a.mem_limit), 1),
        "work_path": a.work_path, "test_duration_target_s": a.duration, "ab_mode": a.ab_mode,
        "node_cpu_allocatable_m": parse_cpu(a.node_cpu), "node_mem_allocatable_mi": round(parse_mem_mi(a.node_mem), 1),
        "restarts_during_test": a.restarts,
        **{k: ab.get(k) for k in COLUMNS if k in ab},
        **sample_stats(a.samples, a.config_id, a.start, a.end),
        **{k: v for k, v in prom.items() if k in COLUMNS},
    }
    new = not os.path.exists(a.out) or os.path.getsize(a.out) == 0
    with open(a.out, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in COLUMNS})
    print(f"recorded {a.config_id}: rps={row.get('rps')} mean={row.get('time_per_request_ms')}ms "
          f"p95={row.get('p95_ms')}ms failed={row.get('failed_requests')} "
          f"cpu/pod avg={row.get('cpu_avg_m_per_pod')}m (prom {row.get('prom_cpu_avg_m_per_pod')}m)")


if __name__ == "__main__":
    main()
