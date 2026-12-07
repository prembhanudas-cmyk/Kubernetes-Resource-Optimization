"""Tests for the ab parser and result recorder (synthetic inputs only)."""
import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "load-testing"))
from parse_ab import AbParseError, parse  # noqa: E402
from record_result import parse_cpu, parse_mem_mi  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "ab_output_sample.txt"


def test_parse_ab_fields():
    r = parse(FIXTURE.read_text())
    assert r["concurrency"] == 20
    assert r["requests_completed"] == 1234
    # ab reported 3 "failed" but all were Length mismatches: not real failures
    assert r["failed_ab_reported"] == 3 and r["failed_length"] == 3
    assert r["failed_requests"] == 0
    assert r["non_2xx"] == 2
    assert r["rps"] == 20.56
    assert r["time_per_request_ms"] == 972.64
    assert r["time_per_request_all_ms"] == 48.632
    assert r["duration_s"] == 60.012
    assert (r["p50_ms"], r["p95_ms"], r["p99_ms"], r["max_ms"]) == (951, 1350, 1800, 2101)
    assert r["min_ms"] == 46


def test_ab_exception_storm_not_counted_as_failures():
    text = FIXTURE.read_text().replace("Failed requests:        3", "Failed requests:        22834943").replace(
        "(Connect: 0, Receive: 0, Length: 3, Exceptions: 0)", "(Connect: 0, Receive: 1, Length: 798, Exceptions: 22834144)")
    r = parse(text)
    assert r["failed_requests"] == 1 and r["failed_exceptions"] == 22834144


def test_parse_ab_rejects_incomplete_output():
    with pytest.raises(AbParseError):
        parse("apr_socket_recv: Connection refused (111)\n")


@pytest.mark.parametrize("raw, m", [("250m", 250), ("1", 1000), ("0.5", 500), ("1500000n", 1.5)])
def test_parse_cpu(raw, m):
    assert parse_cpu(raw) == pytest.approx(m)


@pytest.mark.parametrize("raw, mi", [("64Mi", 64), ("1Gi", 1024), ("131072Ki", 128), ("67108864", 64)])
def test_parse_mem(raw, mi):
    assert parse_mem_mi(raw) == pytest.approx(mi)


def test_record_result_end_to_end(tmp_path):
    samples = tmp_path / "samples.csv"
    samples.write_text("run_id,config_id,epoch,pod,cpu_m,mem_mi\n"
                       "r,c1,100,p1,400,50\nr,c1,110,p1,500,52\nr,c1,110,p2,300,48\n"
                       "r,c1,999,p1,9999,999\n"            # outside window: ignored
                       "r,other,105,p1,9999,999\n")        # other config: ignored
    prom = tmp_path / "prom.json"
    prom.write_text(json.dumps({"prom_cpu_avg_m_per_pod": 410.5, "prom_throttled_pct": 12.0}))
    out = tmp_path / "exp.csv"
    cmd = [sys.executable, str(ROOT / "load-testing" / "record_result.py"),
           "--run-id", "r", "--experiment", "replica_scaling", "--config-id", "c1", "--ab", str(FIXTURE),
           "--samples", str(samples), "--prom", str(prom), "--out", str(out), "--work-path", "/work",
           "--ab-mode", "host", "--cpu-request", "100m", "--cpu-limit", "500m", "--mem-request", "64Mi",
           "--mem-limit", "256Mi", "--node-cpu", "4", "--node-mem", "6000000Ki", "--start", "100", "--end", "120",
           "--replicas", "2", "--duration", "60"]
    subprocess.run(cmd, check=True, capture_output=True)
    row = next(csv.DictReader(out.open()))
    assert row["rps"] == "20.56" and row["replicas"] == "2"
    assert float(row["cpu_avg_m_per_pod"]) == 375.0      # mean of per-pod means (p1: 450, p2: 300)
    assert float(row["cpu_max_m_per_pod"]) == 500.0
    assert row["top_samples"] == "3"
    assert row["prom_cpu_avg_m_per_pod"] == "410.5"
    assert float(row["node_cpu_allocatable_m"]) == 4000.0
