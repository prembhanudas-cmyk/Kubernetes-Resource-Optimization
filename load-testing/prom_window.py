#!/usr/bin/env python3
"""Query Prometheus for resource usage of the app pods during a test window.

Usage: prom_window.py <prometheus-url> <start-epoch> <end-epoch> [namespace]
Prints JSON with per-pod averages/maxima. Uses only the standard library.
Returns {} (and exit 0) if Prometheus is unreachable, so the load test still
records ab + kubectl-top results; the CSV columns are then left empty.
"""
import json
import sys
import urllib.parse
import urllib.request


def query_range(base, expr, start, end, step=5):
    qs = urllib.parse.urlencode({"query": expr, "start": start, "end": end, "step": step})
    with urllib.request.urlopen(f"{base.rstrip('/')}/api/v1/query_range?{qs}", timeout=15) as r:
        body = json.load(r)
    if body.get("status") != "success":
        raise RuntimeError(body)
    return body["data"]["result"]


def series_values(result):
    vals = []
    for s in result:
        vals.extend(float(v) for _, v in s["values"] if v not in ("NaN", "+Inf", "-Inf"))
    return vals


def per_pod_stats(result, scale=1.0):
    """Average-of-per-pod-means and overall max across pods."""
    means, peak = [], 0.0
    for s in result:
        v = [float(x) * scale for _, x in s["values"] if x not in ("NaN", "+Inf", "-Inf")]
        if v:
            means.append(sum(v) / len(v))
            peak = max(peak, max(v))
    if not means:
        return None, None
    return round(sum(means) / len(means), 2), round(peak, 2)


def collect(base, start, end, ns="kro"):
    sel = f'namespace="{ns}",pod=~"kro-app-.*",container="app"'
    out = {}
    cpu = query_range(base, f"sum by (pod) (rate(container_cpu_usage_seconds_total{{{sel}}}[30s]))", start, end)
    out["prom_cpu_avg_m_per_pod"], out["prom_cpu_max_m_per_pod"] = per_pod_stats(cpu, 1000)
    mem = query_range(base, f"sum by (pod) (container_memory_working_set_bytes{{{sel}}})", start, end)
    out["prom_mem_avg_mi_per_pod"], out["prom_mem_max_mi_per_pod"] = per_pod_stats(mem, 1 / 1048576)
    thr = query_range(base,
                      f"100 * sum(rate(container_cpu_cfs_throttled_periods_total{{{sel}}}[30s])) / "
                      f"sum(rate(container_cpu_cfs_periods_total{{{sel}}}[30s]))", start, end)
    tv = series_values(thr)
    out["prom_throttled_pct"] = round(sum(tv) / len(tv), 2) if tv else None
    lat = query_range(base,
                      f'histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket'
                      f'{{namespace="{ns}",endpoint="/work"}}[30s])))', start, end)
    lv = series_values(lat)
    out["prom_server_p95_ms"] = round(1000 * sum(lv) / len(lv), 2) if lv else None
    return out


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    base, start, end = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    ns = sys.argv[4] if len(sys.argv) > 4 else "kro"
    try:
        print(json.dumps(collect(base, start, end, ns)))
    except Exception as exc:  # unreachable / no data: record nothing rather than guess
        print(f"prometheus query failed: {exc}", file=sys.stderr)
        print("{}")
