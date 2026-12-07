"""Load measured results and derive the metrics the recommendation rules use.

Every derived column is computed from measured columns of
results/experiments.csv - nothing here is assumed or hard-coded.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

REQUIRED = ["experiment", "config_id", "replicas", "cpu_request_m", "cpu_limit_m",
            "mem_request_mi", "mem_limit_mi", "requests_completed", "failed_requests", "rps",
            "time_per_request_ms"]


@dataclass
class Thresholds:
    """Decision thresholds. Change them here (or via CLI flags) and re-run."""
    latency_slo_p95_ms: float = 500.0      # p95 response-time target
    cpu_limit_saturation: float = 0.90     # peak CPU >= 90% of limit -> limit is binding
    throttle_pct_high: float = 25.0        # >25% of CFS periods throttled
    cpu_request_under: float = 1.5         # avg usage > 150% of request -> under-requested
    cpu_request_over: float = 0.30         # avg usage < 30% of request -> over-requested
    mem_limit_risk: float = 0.85           # peak memory >= 85% of limit -> OOM risk
    mem_limit_excess: float = 0.30         # peak memory < 30% of limit -> limit oversized
    mem_request_over: float = 0.40         # peak memory < 40% of request -> request oversized
    replica_target_fraction: float = 0.90  # smallest replica count reaching 90% of best throughput
    marginal_gain_min_pct: float = 10.0    # adding replicas that gives <10% more rps = diminishing return
    node_cpu_saturation: float = 0.80      # namespace CPU >= 80% of node allocatable
    cpu_headroom: float = 1.2              # request = measured * 1.2
    mem_headroom_request: float = 1.2
    mem_headroom_limit: float = 1.5


class DataError(ValueError):
    pass


def load(path) -> pd.DataFrame:
    try:
        df = pd.read_csv(path)
    except FileNotFoundError:
        raise DataError(f"{path} not found - run the load tests first (make loadtest)")
    if df.empty:
        raise DataError(f"{path} has no rows")
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise DataError(f"{path} is missing columns: {', '.join(missing)}")
    return derive(df)


def col(df, name, default=np.nan) -> pd.Series:
    """Numeric column, or a constant Series when the column is absent (older CSVs)."""
    if name in df:
        return pd.to_numeric(df[name], errors="coerce")
    return pd.Series(default, index=df.index, dtype="float64")


def _pick(df, primary, fallback):
    """Prefer Prometheus (cAdvisor, continuous) and fall back to kubectl-top samples."""
    p, f = col(df, primary), col(df, fallback)
    value = p.where(p.notna(), f)
    source = np.where(p.notna(), "prometheus", np.where(f.notna(), "kubectl-top", "none"))
    return value, source


def derive(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    # If a run was repeated, keep the most recent measurement per configuration.
    if "end_epoch" in df:
        df = df.sort_values("end_epoch").drop_duplicates(["experiment", "config_id"], keep="last")
    df["cpu_used_m"], df["cpu_source"] = _pick(df, "prom_cpu_avg_m_per_pod", "cpu_avg_m_per_pod")
    df["cpu_peak_m"], _ = _pick(df, "prom_cpu_max_m_per_pod", "cpu_max_m_per_pod")
    df["mem_used_mi"], df["mem_source"] = _pick(df, "prom_mem_avg_mi_per_pod", "mem_avg_mi_per_pod")
    df["mem_peak_mi"], _ = _pick(df, "prom_mem_max_mi_per_pod", "mem_max_mi_per_pod")

    df["cpu_used_pct_of_request"] = 100 * df["cpu_used_m"] / df["cpu_request_m"]
    df["cpu_peak_pct_of_limit"] = 100 * df["cpu_peak_m"] / df["cpu_limit_m"]
    df["mem_peak_pct_of_request"] = 100 * df["mem_peak_mi"] / df["mem_request_mi"]
    df["mem_peak_pct_of_limit"] = 100 * df["mem_peak_mi"] / df["mem_limit_mi"]

    df["total_cpu_used_m"] = df["cpu_used_m"] * df["replicas"]
    df["total_cpu_request_m"] = df["cpu_request_m"] * df["replicas"]
    df["total_cpu_limit_m"] = df["cpu_limit_m"] * df["replicas"]
    if "node_cpu_allocatable_m" in df:
        df["node_cpu_used_pct"] = 100 * df["total_cpu_used_m"] / df["node_cpu_allocatable_m"]

    bad = col(df, "failed_requests", 0).fillna(0) + col(df, "non_2xx", 0).fillna(0)
    df["error_pct"] = 100 * bad / df["requests_completed"].where(df["requests_completed"] > 0)
    df["rps_per_core_limit"] = df["rps"] / (df["total_cpu_limit_m"] / 1000)
    df["rps_per_core_used"] = df["rps"] / (df["total_cpu_used_m"] / 1000)
    return df


def replica_analysis(df: pd.DataFrame) -> pd.DataFrame:
    """Scaling efficiency of the replica_scaling experiment (same resources, different replicas)."""
    r = df[df["experiment"] == "replica_scaling"].sort_values("replicas").copy()
    if r.empty:
        return r
    base = r.iloc[0]
    r["speedup"] = r["rps"] / base["rps"]
    r["ideal_speedup"] = r["replicas"] / base["replicas"]
    r["scaling_efficiency_pct"] = 100 * r["speedup"] / r["ideal_speedup"]
    r["marginal_rps_gain_pct"] = 100 * r["rps"].pct_change()
    r["latency_change_pct_vs_base"] = 100 * (r["time_per_request_ms"] / base["time_per_request_ms"] - 1)
    cols = ["replicas", "rps", "speedup", "ideal_speedup", "scaling_efficiency_pct", "marginal_rps_gain_pct",
            "time_per_request_ms", "latency_change_pct_vs_base", "p95_ms", "error_pct",
            "cpu_used_m", "cpu_peak_m", "cpu_peak_pct_of_limit", "mem_peak_mi",
            "total_cpu_used_m", "node_cpu_used_pct"]
    return r[[c for c in cols if c in r]].reset_index(drop=True)


def round_up(value: float, step: float) -> float:
    return float(np.ceil(value / step) * step)
