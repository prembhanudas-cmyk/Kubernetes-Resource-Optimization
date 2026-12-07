"""Recommendation rules.

Each rule inspects the measured DataFrame and returns Recommendation objects.
basis = "MEASURED" -> triggered by, and quoting, numbers from your test runs
basis = "GENERAL"  -> Kubernetes best practice that applies regardless of data
A rule that has no data to work with emits nothing (it never guesses).
"""
from dataclasses import asdict, dataclass, field

import pandas as pd

from .analysis import Thresholds, col, replica_analysis, round_up


@dataclass
class Recommendation:
    id: str
    category: str          # replicas | cpu | memory | latency | reliability | bottleneck | qos
    severity: str          # high | medium | low | info
    basis: str             # MEASURED | GENERAL
    title: str
    detail: str
    action: str
    evidence: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


def _f(x, nd=1):
    return None if pd.isna(x) else round(float(x), nd)


def rec_replicas(df, t: Thresholds):
    out = []
    ra = replica_analysis(df)
    if len(ra) < 2:
        return out
    best = ra.loc[ra["rps"].idxmax()]
    ok_err = ra["error_pct"].fillna(0) == 0
    pool = ra[ok_err] if ok_err.any() else ra
    has_p95 = "p95_ms" in ra and ra["p95_ms"].notna().any()
    if has_p95 and (pool["p95_ms"] <= t.latency_slo_p95_ms).any():
        pool = pool[pool["p95_ms"] <= t.latency_slo_p95_ms]
    target = pool[pool["rps"] >= t.replica_target_fraction * best["rps"]]
    if target.empty:
        target = ra[ra["rps"] >= t.replica_target_fraction * best["rps"]]
    chosen = target.sort_values("replicas").iloc[0]
    notes = []
    if has_p95:
        if chosen["p95_ms"] <= t.latency_slo_p95_ms:
            notes.append(f"p95 {_f(chosen['p95_ms'])} ms is within the {int(t.latency_slo_p95_ms)} ms target")
        else:
            notes.append(f"p95 {_f(chosen['p95_ms'])} ms is still above the {int(t.latency_slo_p95_ms)} ms target, "
                         f"so more replicas or more CPU per pod would be needed to meet it")
    notes.append("no failed requests" if pd.isna(chosen["error_pct"]) or chosen["error_pct"] == 0
                 else f"{_f(chosen['error_pct'], 2)}% failed requests")
    largest = int(ra["replicas"].max())
    out.append(Recommendation(
        "REP-01", "replicas", "medium", "MEASURED",
        f"Run {int(chosen['replicas'])} replica(s) for this workload",
        f"{int(chosen['replicas'])} replicas delivered {_f(chosen['rps'])} req/s, which is "
        f"{_f(100 * chosen['rps'] / best['rps'])}% of the best measured throughput "
        f"({_f(best['rps'])} req/s at {int(best['replicas'])} replicas), with mean response time "
        f"{_f(chosen['time_per_request_ms'])} ms. It is the smallest tested count that reaches "
        f"{int(100 * t.replica_target_fraction)}% of peak throughput; " + "; ".join(notes) + "."
        + (f" Throughput was still rising at {largest} replicas (the largest count tested), so the true optimum "
           f"may be higher." if int(best["replicas"]) == largest else ""),
        f"kubectl -n kro scale deployment/kro-app --replicas={int(chosen['replicas'])}",
        {"replicas_tested": ra["replicas"].tolist(), "rps": [_f(v) for v in ra["rps"]],
         "chosen": int(chosen["replicas"])}))

    # diminishing returns
    for _, row in ra.iloc[1:].iterrows():
        gain = row["marginal_rps_gain_pct"]
        if pd.notna(gain) and gain < t.marginal_gain_min_pct:
            prev = ra[ra["replicas"] < row["replicas"]].iloc[-1]
            reason = _bottleneck_reason(row, t)
            out.append(Recommendation(
                f"REP-02-{int(row['replicas'])}", "bottleneck", "medium", "MEASURED",
                f"Diminishing returns beyond {int(prev['replicas'])} replicas",
                f"Going from {int(prev['replicas'])} to {int(row['replicas'])} replicas changed throughput by "
                f"only {_f(gain)}% ({_f(prev['rps'])} -> {_f(row['rps'])} req/s). {reason}",
                "Do not add replicas beyond this point on this node; remove the bottleneck first.",
                {"from_replicas": int(prev["replicas"]), "to_replicas": int(row["replicas"]),
                 "marginal_gain_pct": _f(gain), "node_cpu_used_pct": _f(row.get("node_cpu_used_pct"))}))
            break
    # scaling helped strongly
    last = ra.iloc[-1]
    if last["scaling_efficiency_pct"] >= 70 and len(ra) >= 3:
        out.append(Recommendation(
            "REP-03", "replicas", "info", "MEASURED", "Workload scales horizontally",
            f"At {int(last['replicas'])} replicas throughput was {_f(last['speedup'], 2)}x the "
            f"{int(ra.iloc[0]['replicas'])}-replica baseline (scaling efficiency {_f(last['scaling_efficiency_pct'])}%).",
            "Horizontal scaling (more replicas / HPA) is an effective lever for this workload.",
            {"speedup": _f(last["speedup"], 2), "efficiency_pct": _f(last["scaling_efficiency_pct"])}))
    return out


def _bottleneck_reason(row, t):
    node = row.get("node_cpu_used_pct")
    if pd.notna(node) and node >= 100 * t.node_cpu_saturation:
        return (f"The app pods together used {_f(node)}% of the node's allocatable CPU, so the single "
                f"Minikube node itself is saturated: extra pods only share the same CPU.")
    if pd.notna(row.get("cpu_peak_pct_of_limit")) and row["cpu_peak_pct_of_limit"] < 100 * t.cpu_limit_saturation:
        return (f"Per-pod CPU peaked at {_f(row['cpu_peak_pct_of_limit'])}% of its limit, so pods were not CPU-bound; "
                f"the limit is elsewhere (load generator, test concurrency, node networking or other node load).")
    return "Pods were at their CPU limit and the node was not saturated - check the load generator's own CPU."


def rec_cpu(df, t: Thresholds):
    out = []
    d = df[df["cpu_used_m"].notna()]
    if d.empty:
        return out
    # binding limit
    sat = d[(d["cpu_peak_pct_of_limit"] >= 100 * t.cpu_limit_saturation) |
            (col(d, "prom_throttled_pct") >= t.throttle_pct_high)]
    if not sat.empty:
        names = ", ".join(sat["config_id"])
        thr = col(sat, "prom_throttled_pct")
        out.append(Recommendation(
            "CPU-01", "cpu", "high", "MEASURED", "CPU limit is the binding constraint under load",
            f"In {len(sat)} configuration(s) ({names}) peak per-pod CPU reached "
            f"{_f(sat['cpu_peak_pct_of_limit'].max())}% of the CPU limit"
            + (f" and up to {_f(thr.max())}% of CFS periods were throttled" if thr.notna().any() else "")
            + ". When a container hits its CPU limit the kernel throttles it, which shows up as higher response time.",
            "Raise the CPU limit or add replicas; compare the resource_profile runs to see which helps more.",
            {"configs": sat["config_id"].tolist(), "max_peak_pct_of_limit": _f(sat["cpu_peak_pct_of_limit"].max())}))
    # request sizing (per distinct resource config, using the busiest measured run)
    for (creq, clim), g in d.groupby(["cpu_request_m", "cpu_limit_m"]):
        busiest = g.loc[g["cpu_used_m"].idxmax()]
        used, pct = busiest["cpu_used_m"], busiest["cpu_used_pct_of_request"]
        suggested = max(50.0, round_up(used * t.cpu_headroom, 50))
        ev = {"cpu_request_m": creq, "cpu_limit_m": clim, "measured_avg_m": _f(used),
              "pct_of_request": _f(pct), "config": busiest["config_id"], "suggested_request_m": suggested}
        if pct >= 100 * t.cpu_request_under:
            out.append(Recommendation(
                f"CPU-02-{int(creq)}-{int(clim)}", "cpu", "high", "MEASURED", f"CPU request of {int(creq)}m is too low",
                f"Under load each pod used on average {_f(used)}m CPU ({_f(pct)}% of its {int(creq)}m request, "
                f"run {busiest['config_id']}). The scheduler only reserves the request, so it can place too many "
                f"such pods on one node and they then compete for CPU.",
                f"Increase requests.cpu to about {int(suggested)}m (measured average x {t.cpu_headroom})"
                + (f" and keep limits.cpu >= {int(suggested)}m" if suggested > clim else "") + ".", ev))
        elif pct <= 100 * t.cpu_request_over:
            out.append(Recommendation(
                f"CPU-03-{int(creq)}-{int(clim)}", "cpu", "low", "MEASURED", f"CPU request of {int(creq)}m is larger than needed",
                f"Even in the busiest run ({busiest['config_id']}) average usage was {_f(used)}m, only {_f(pct)}% "
                f"of the {int(creq)}m request. Reserved-but-unused CPU cannot be given to other pods.",
                f"Review the allocation: about {int(suggested)}m would still cover the measured load with "
                f"{int((t.cpu_headroom - 1) * 100)}% headroom.", ev))
    return out


def rec_memory(df, t: Thresholds):
    out = []
    d = df[df["mem_peak_mi"].notna()]
    if d.empty:
        return out
    for (mreq, mlim), g in d.groupby(["mem_request_mi", "mem_limit_mi"]):
        peak = g["mem_peak_mi"].max()
        pct_lim, pct_req = 100 * peak / mlim, 100 * peak / mreq
        req_s = max(32.0, round_up(peak * t.mem_headroom_request, 16))
        lim_s = max(req_s, round_up(peak * t.mem_headroom_limit, 32))
        ev = {"mem_request_mi": mreq, "mem_limit_mi": mlim, "peak_mi": _f(peak),
              "pct_of_limit": _f(pct_lim), "pct_of_request": _f(pct_req),
              "suggested_request_mi": req_s, "suggested_limit_mi": lim_s}
        if pct_lim >= 100 * t.mem_limit_risk:
            out.append(Recommendation(
                f"MEM-01-{int(mreq)}-{int(mlim)}", "memory", "high", "MEASURED", "Memory close to the limit (OOM-kill risk)",
                f"Peak working-set memory was {_f(peak)} Mi = {_f(pct_lim)}% of the {int(mlim)} Mi limit. "
                f"Exceeding the limit makes the kernel OOM-kill the container.",
                f"Raise limits.memory to about {int(lim_s)} Mi and requests.memory to {int(req_s)} Mi.", ev))
        elif pct_req > 100:
            out.append(Recommendation(
                f"MEM-02-{int(mreq)}-{int(mlim)}", "memory", "medium", "MEASURED", "Memory request below actual usage",
                f"Peak memory {_f(peak)} Mi exceeds the {int(mreq)} Mi request ({_f(pct_req)}%). Pods using more "
                f"than their request are evicted first when the node runs short of memory.",
                f"Increase requests.memory to about {int(req_s)} Mi.", ev))
        if pct_lim <= 100 * t.mem_limit_excess:
            out.append(Recommendation(
                f"MEM-03-{int(mreq)}-{int(mlim)}", "memory", "low", "MEASURED", "Memory limit much larger than usage",
                f"Peak memory {_f(peak)} Mi is only {_f(pct_lim)}% of the {int(mlim)} Mi limit for this workload.",
                f"Review the allocation; a limit of about {int(lim_s)} Mi would still leave "
                f"{int((t.mem_headroom_limit - 1) * 100)}% headroom over the measured peak. Keep extra room if "
                f"other endpoints (e.g. /work?type=memory) allocate more.", ev))
        elif pct_req <= 100 * t.mem_request_over:
            out.append(Recommendation(
                f"MEM-04-{int(mreq)}-{int(mlim)}", "memory", "low", "MEASURED", "Memory request larger than needed",
                f"Peak memory {_f(peak)} Mi is {_f(pct_req)}% of the {int(mreq)} Mi request.",
                f"About {int(req_s)} Mi would cover the measured peak with headroom.", ev))
    return out


def rec_latency_and_reliability(df, t: Thresholds):
    out = []
    if "p95_ms" in df:
        slow = df[df["p95_ms"] > t.latency_slo_p95_ms]
        for _, r in slow.iterrows():
            out.append(Recommendation(
                f"LAT-01-{r['config_id']}", "latency", "medium", "MEASURED",
                f"p95 response time above {int(t.latency_slo_p95_ms)} ms ({r['config_id']})",
                f"p95 was {_f(r['p95_ms'])} ms (mean {_f(r['time_per_request_ms'])} ms) with "
                f"{int(r['replicas'])} replica(s) at {r['cpu_limit_m']:.0f}m CPU limit; per-pod CPU peaked at "
                f"{_f(r['cpu_peak_pct_of_limit'])}% of limit.",
                "Investigate: if CPU is at the limit, add replicas or raise the limit; otherwise look at "
                "request queuing (gunicorn threads) and the load generator.",
                {"p95_ms": _f(r["p95_ms"]), "config": r["config_id"]}))
        tail = df[(df.get("p99_ms").notna()) & (df.get("p50_ms") > 0) & (df["p99_ms"] / df["p50_ms"] >= 5)] \
            if "p99_ms" in df and "p50_ms" in df else df.iloc[0:0]
        for _, r in tail.iterrows():
            out.append(Recommendation(
                f"LAT-02-{r['config_id']}", "latency", "low", "MEASURED", f"Long latency tail ({r['config_id']})",
                f"p99 ({_f(r['p99_ms'])} ms) is {_f(r['p99_ms'] / r['p50_ms'])}x the median ({_f(r['p50_ms'])} ms): "
                f"some requests wait much longer than typical ones, a sign of queueing or CPU throttling.",
                "Check CPU throttling for this configuration in Grafana.", {"config": r["config_id"]}))
    errs = df[df["error_pct"].fillna(0) > 0]
    for _, r in errs.iterrows():
        out.append(Recommendation(
            f"REL-01-{r['config_id']}", "reliability", "high", "MEASURED", f"Failed requests in {r['config_id']}",
            f"{_f(r['error_pct'], 2)}% of requests failed or returned non-2xx.",
            "Check pod logs and events (kubectl -n kro get events) for this run's time window.",
            {"error_pct": _f(r["error_pct"], 2)}))
    if "restarts_during_test" in df:
        rs = df[col(df, "restarts_during_test", 0).fillna(0) > 0]
        for _, r in rs.iterrows():
            out.append(Recommendation(
                f"REL-02-{r['config_id']}", "reliability", "high", "MEASURED",
                f"Container restarts during {r['config_id']}",
                f"{int(r['restarts_during_test'])} restart(s) happened during the test (OOMKilled or failed probes).",
                "Run kubectl -n kro describe pod <pod> and check 'Last State'.", {}))
    return out


def rec_resource_profiles(df, t: Thresholds):
    out = []
    p = df[df["experiment"] == "resource_profile"].sort_values("cpu_limit_m")
    if len(p) < 2:
        return out
    best = p.loc[p["rps"].idxmax()]
    eff = p.loc[p["rps_per_core_limit"].idxmax()]
    lo, hi = p.iloc[0], p.iloc[-1]
    gain = 100 * (hi["rps"] / lo["rps"] - 1)
    limit_ratio = hi["cpu_limit_m"] / lo["cpu_limit_m"]
    out.append(Recommendation(
        "PRF-01", "cpu", "medium", "MEASURED", "Effect of CPU limit on throughput",
        f"With {int(lo['replicas'])} replicas, raising the CPU limit from {int(lo['cpu_limit_m'])}m to "
        f"{int(hi['cpu_limit_m'])}m ({limit_ratio:.1f}x) changed throughput by {_f(gain)}% "
        f"({_f(lo['rps'])} -> {_f(hi['rps'])} req/s) and mean response time from "
        f"{_f(lo['time_per_request_ms'])} to {_f(hi['time_per_request_ms'])} ms. "
        f"Highest throughput: {best['config_id']}; most requests per allocated CPU core: {eff['config_id']} "
        f"({_f(eff['rps_per_core_limit'])} req/s per core).",
        ("A larger CPU limit clearly helps: this workload is CPU-bound per pod."
         if gain >= 25 else
         "A larger CPU limit gives little benefit: prefer the smaller allocation and scale with replicas."),
        {"profiles": p["config_id"].tolist(), "rps": [_f(v) for v in p["rps"]]}))
    return out


def rec_general(df, t: Thresholds, qos=None):
    out = [
        Recommendation("GEN-01", "replicas", "info", "GENERAL", "Automate replica count with an HPA",
                       "A HorizontalPodAutoscaler adds/removes replicas from observed CPU utilisation, "
                       "so you do not need to hand-pick a fixed replica count.",
                       "kubectl -n kro autoscale deployment kro-app --cpu-percent=70 --min=<recommended> --max=<node capacity>"),
        Recommendation("GEN-02", "cpu", "info", "GENERAL", "Base requests on measured usage, re-measure regularly",
                       "Requests should track real (p90-p95) usage plus headroom; usage changes with every release.",
                       "Repeat these load tests after significant code changes."),
        Recommendation("GEN-03", "qos", "info", "GENERAL", "Avoid BestEffort pods for real services",
                       "BestEffort pods have no reservation and are evicted first under node pressure. "
                       "Use Guaranteed (requests == limits) for latency-critical services and Burstable for the rest.",
                       "Always set at least requests for cpu and memory."),
        Recommendation("GEN-04", "bottleneck", "info", "GENERAL", "Single-node test environment",
                       "All replicas share one Minikube node, and the load generator runs on the same machine, so "
                       "results show relative trends; absolute numbers will differ on a multi-node cluster.",
                       "Validate final settings on the target cluster before production."),
    ]
    if qos is not None and not qos.empty:
        desc = "; ".join(f"{r.deployment} -> {r.qos_class}" for r in qos.itertuples())
        out.append(Recommendation("QOS-01", "qos", "info", "MEASURED", "QoS classes observed in the cluster",
                                  f"Kubernetes assigned: {desc}.",
                                  "Use the Guaranteed pattern for the production deployment if predictable latency matters.",
                                  {"qos": qos.to_dict(orient="records")}))
    return out


def generate(df: pd.DataFrame, t: Thresholds, qos=None):
    recs = []
    for rule in (rec_replicas, rec_cpu, rec_memory, rec_latency_and_reliability, rec_resource_profiles):
        recs.extend(rule(df, t))
    recs.extend(rec_general(df, t, qos))
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    recs.sort(key=lambda r: (r.basis != "MEASURED", order[r.severity], r.id))
    return recs
