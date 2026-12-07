"""Tests for the optimisation engine.

The DataFrames below are SYNTHETIC test inputs built to trigger specific
rules; they are not project measurements.
"""
import json

import pandas as pd
import pytest

from optimizer.analysis import DataError, Thresholds, derive, load, replica_analysis
from optimizer.engine import main
from optimizer.rules import generate


def make_df(rows):
    base = {"experiment": "replica_scaling", "cpu_request_m": 100, "cpu_limit_m": 500, "mem_request_mi": 64,
            "mem_limit_mi": 256, "failed_requests": 0, "non_2xx": 0, "node_cpu_allocatable_m": 4000,
            "restarts_during_test": 0}
    data = []
    for i, r in enumerate(rows):
        d = {**base, **r}
        d.setdefault("config_id", f"{d['experiment']}_r{d['replicas']}_{i}")
        d.setdefault("end_epoch", 1000 + i)
        d.setdefault("requests_completed", int(d["rps"] * 60))
        data.append(d)
    return derive(pd.DataFrame(data))


SCALING = [  # synthetic: near-linear to 3 replicas, then flat (node saturated)
    dict(replicas=1, rps=30, time_per_request_ms=660, p50_ms=640, p95_ms=900, p99_ms=1000,
         cpu_avg_m_per_pod=490, cpu_max_m_per_pod=500, mem_avg_mi_per_pod=40, mem_max_mi_per_pod=45),
    dict(replicas=2, rps=58, time_per_request_ms=345, p50_ms=330, p95_ms=480, p99_ms=520,
         cpu_avg_m_per_pod=480, cpu_max_m_per_pod=500, mem_avg_mi_per_pod=41, mem_max_mi_per_pod=46),
    dict(replicas=3, rps=84, time_per_request_ms=238, p50_ms=230, p95_ms=330, p99_ms=380,
         cpu_avg_m_per_pod=470, cpu_max_m_per_pod=498, mem_avg_mi_per_pod=41, mem_max_mi_per_pod=47),
    dict(replicas=5, rps=88, time_per_request_ms=227, p50_ms=220, p95_ms=320, p99_ms=370,
         cpu_avg_m_per_pod=700 * 0 + 690, cpu_max_m_per_pod=700, mem_avg_mi_per_pod=42, mem_max_mi_per_pod=48,
         cpu_limit_m=1000, cpu_request_m=100),
]


def ids(recs):
    return {r.id.split("-")[0] + "-" + r.id.split("-")[1] for r in recs}


def test_replica_analysis_speedup():
    df = make_df(SCALING[:3])
    ra = replica_analysis(df)
    assert list(ra["replicas"]) == [1, 2, 3]
    assert ra["speedup"].iloc[2] == pytest.approx(2.8)
    assert ra["scaling_efficiency_pct"].iloc[1] == pytest.approx(96.67, abs=0.01)


def test_recommends_smallest_replicas_reaching_target():
    df = make_df(SCALING[:3] + [dict(SCALING[3], cpu_limit_m=500, cpu_avg_m_per_pod=340, cpu_max_m_per_pod=360)])
    recs = generate(df, Thresholds())
    rep = next(r for r in recs if r.id == "REP-01")
    assert rep.basis == "MEASURED"
    assert rep.evidence["chosen"] == 3          # 84 >= 0.9 * 88
    dim = [r for r in recs if r.id.startswith("REP-02")]
    assert dim and dim[0].evidence["from_replicas"] == 3
    # 5 pods x 340m = 1700m of 4000m -> 42.5% node: not node saturation; pods below limit
    assert "not CPU-bound" in dim[0].detail


def test_detects_node_saturation():
    rows = [dict(r, cpu_limit_m=1000, cpu_avg_m_per_pod=r["rps"] * 40 / r["replicas"]) for r in SCALING[:3]]
    rows.append(dict(SCALING[3], cpu_limit_m=1000, cpu_avg_m_per_pod=700, cpu_max_m_per_pod=750))
    recs = generate(make_df(rows), Thresholds())
    dim = next(r for r in recs if r.id.startswith("REP-02"))
    assert "node" in dim.detail and dim.evidence["node_cpu_used_pct"] == 87.5


def test_cpu_limit_binding_and_request_too_low():
    recs = generate(make_df(SCALING[:2]), Thresholds())
    by = {r.id: r for r in recs}
    assert "CPU-01" in by and by["CPU-01"].severity == "high"
    low = by["CPU-02-100-500"]
    assert low.evidence["measured_avg_m"] == 490
    assert low.evidence["suggested_request_m"] == 600   # 490*1.2=588 -> round up to 50m


def test_cpu_request_oversized():
    df = make_df([dict(replicas=1, rps=10, time_per_request_ms=50, cpu_request_m=1000, cpu_limit_m=1000,
                       cpu_avg_m_per_pod=120, cpu_max_m_per_pod=150, mem_max_mi_per_pod=40, mem_avg_mi_per_pod=40)])
    rec = next(r for r in generate(df, Thresholds()) if r.id == "CPU-03-1000-1000")
    assert rec.evidence["suggested_request_m"] == 150


def test_memory_rules():
    near = make_df([dict(replicas=1, rps=10, time_per_request_ms=50, cpu_avg_m_per_pod=90, cpu_max_m_per_pod=95,
                         mem_avg_mi_per_pod=220, mem_max_mi_per_pod=230)])
    recs = {r.id: r for r in generate(near, Thresholds())}
    assert "MEM-01-64-256" in recs and recs["MEM-01-64-256"].evidence["suggested_limit_mi"] == 352
    small = make_df([dict(replicas=1, rps=10, time_per_request_ms=50, cpu_avg_m_per_pod=90,
                          cpu_max_m_per_pod=95, mem_avg_mi_per_pod=40, mem_max_mi_per_pod=45)])
    recs = {r.id: r for r in generate(small, Thresholds())}
    assert "MEM-03-64-256" in recs and "MEM-01-64-256" not in recs


def test_latency_errors_restarts():
    df = make_df([dict(replicas=1, rps=10, time_per_request_ms=900, p50_ms=100, p95_ms=1500, p99_ms=2000,
                       failed_requests=6, restarts_during_test=1, cpu_avg_m_per_pod=90, cpu_max_m_per_pod=95,
                       mem_avg_mi_per_pod=40, mem_max_mi_per_pod=45)])
    found = {r.id.split("-")[0] for r in generate(df, Thresholds())}
    assert {"LAT", "REL"} <= found
    ids_ = [r.id for r in generate(df, Thresholds())]
    assert any(i.startswith("LAT-02") for i in ids_) and any(i.startswith("REL-02") for i in ids_)


def test_slo_threshold_changes_output():
    df = make_df(SCALING[:3])
    strict = [r for r in generate(df, Thresholds(latency_slo_p95_ms=300)) if r.id.startswith("LAT-01")]
    loose = [r for r in generate(df, Thresholds(latency_slo_p95_ms=5000)) if r.id.startswith("LAT-01")]
    assert len(strict) == 3 and len(loose) == 0


def test_resource_profiles():
    df = make_df([dict(experiment="resource_profile", replicas=2, cpu_request_m=c, cpu_limit_m=l, rps=rps,
                       time_per_request_ms=tpr, cpu_avg_m_per_pod=l * 0.95, cpu_max_m_per_pod=l,
                       mem_avg_mi_per_pod=40, mem_max_mi_per_pod=45)
                  for c, l, rps, tpr in [(100, 250, 30, 660), (250, 500, 58, 340), (500, 1000, 100, 200)]])
    rec = next(r for r in generate(df, Thresholds()) if r.id == "PRF-01")
    assert "clearly helps" in rec.action


def test_measured_first_and_general_present():
    recs = generate(make_df(SCALING), Thresholds())
    bases = [r.basis for r in recs]
    assert bases.index("GENERAL") > max(i for i, b in enumerate(bases) if b == "MEASURED")
    assert any(r.id == "GEN-01" for r in recs)


def test_no_data_rules_emit_nothing():
    df = make_df([dict(replicas=1, rps=10, time_per_request_ms=50)])   # no CPU/memory samples
    recs = generate(df, Thresholds())
    assert not [r for r in recs if r.category in ("cpu", "memory") and r.basis == "MEASURED"]


def test_prometheus_preferred_over_top():
    df = make_df([dict(replicas=1, rps=10, time_per_request_ms=50, cpu_avg_m_per_pod=100, prom_cpu_avg_m_per_pod=120)])
    assert df["cpu_used_m"].iloc[0] == 120 and df["cpu_source"].iloc[0] == "prometheus"


def test_load_errors(tmp_path):
    with pytest.raises(DataError):
        load(tmp_path / "missing.csv")
    p = tmp_path / "bad.csv"
    p.write_text("a,b\n1,2\n")
    with pytest.raises(DataError):
        load(p)


def test_cli_end_to_end(tmp_path):
    rows = []
    for i, r in enumerate(SCALING):
        rows.append({"experiment": "replica_scaling", "config_id": f"c{i}", "cpu_request_m": 100,
                     "cpu_limit_m": 500, "mem_request_mi": 64, "mem_limit_mi": 256, "failed_requests": 0,
                     "requests_completed": 1000, "end_epoch": i, **{k: v for k, v in r.items() if k != "cpu_limit_m"}})
    inp = tmp_path / "exp.csv"
    pd.DataFrame(rows).to_csv(inp, index=False)
    out = tmp_path / "reports"
    assert main(["--input", str(inp), "--out", str(out), "--qos", str(tmp_path / "none.csv")]) == 0
    data = json.loads((out / "recommendations.json").read_text())
    assert data["configurations_analysed"] == 4 and data["recommendations"]
    assert (out / "optimization_report.md").read_text().startswith("# Resource Optimisation Report")
    assert len(list((out / "charts").glob("*.png"))) == 4
    assert main(["--input", str(tmp_path / "nope.csv"), "--out", str(out)]) == 2


def test_rep01_when_no_config_meets_slo_or_error_free():
    rows = [dict(r, failed_requests=5) for r in SCALING[:3]]
    rows.append(dict(SCALING[3], cpu_limit_m=500, failed_requests=5))
    rep = next(r for r in generate(make_df(rows), Thresholds(latency_slo_p95_ms=100)) if r.id == "REP-01")
    assert rep.evidence["chosen"] == 3                    # 84 >= 0.9 * 88, not the 1-replica fallback
    assert "still above" in rep.detail and "failed requests" in rep.detail
