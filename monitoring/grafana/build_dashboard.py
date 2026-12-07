"""Generates monitoring/grafana/kro-dashboard.json.

Kept as code so every panel's PromQL query is readable and reviewable.
Run:  python3 monitoring/grafana/build_dashboard.py
"""
import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "prometheus"}
NS = 'namespace="$namespace"'
CTR = 'container!="",container!="POD"'
_id = 0


def _next_id():
    global _id
    _id += 1
    return _id


def target(expr, legend, ref="A", instant=False):
    t = {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref}
    if instant:
        t.update({"instant": True, "range": False, "format": "table"})
    return t


def stat(title, expr, x, y, w=6, h=4, unit="none", desc=""):
    return {"id": _next_id(), "type": "stat", "title": title, "description": desc, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "targets": [target(expr, title)],
            "fieldConfig": {"defaults": {"unit": unit, "color": {"mode": "thresholds"},
                                         "thresholds": {"mode": "absolute", "steps": [{"color": "blue", "value": None}]}},
                            "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                        "colorMode": "value", "graphMode": "area", "textMode": "auto"}}


def ts(title, targets, x, y, w=12, h=8, unit="none", desc="", dashed_refs=()):
    overrides = [{"matcher": {"id": "byFrameRefID", "options": r},
                  "properties": [{"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [10, 10]}},
                                 {"id": "custom.lineWidth", "value": 2}]} for r in dashed_refs]
    return {"id": _next_id(), "type": "timeseries", "title": title, "description": desc, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
            "fieldConfig": {"defaults": {"unit": unit, "custom": {"lineWidth": 1, "fillOpacity": 10,
                                                                  "showPoints": "never"}},
                            "overrides": overrides},
            "options": {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["mean", "max"]},
                        "tooltip": {"mode": "multi", "sort": "desc"}}}


def row(title, y):
    return {"id": _next_id(), "type": "row", "title": title, "collapsed": False,
            "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}


def build():
    p = []
    y = 0
    p.append(row("Deployment status", y)); y += 1
    p.append(stat("Desired replicas", f'sum(kube_deployment_spec_replicas{{{NS}}})', 0, y,
                  desc="spec.replicas of all Deployments in the namespace (kube-state-metrics)"))
    p.append(stat("Available replicas", f'sum(kube_deployment_status_replicas_available{{{NS}}})', 6, y,
                  desc="Replicas that passed their readiness probe"))
    p.append(stat("Running pods", f'sum(kube_pod_status_phase{{{NS},phase="Running"}})', 12, y))
    p.append(stat("Container restarts", f'sum(kube_pod_container_status_restarts_total{{{NS}}})', 18, y,
                  desc="Restarts include OOMKilled and failed liveness probes"))
    y += 4
    p.append(ts("Replica count over time", [
        target(f'sum by (deployment) (kube_deployment_spec_replicas{{{NS}}})', "{{deployment}} desired", "A"),
        target(f'sum by (deployment) (kube_deployment_status_replicas_available{{{NS}}})', "{{deployment}} available", "B"),
    ], 0, y, unit="short"))
    p.append({"id": _next_id(), "type": "table", "title": "Pod status (phase)", "datasource": DS,
              "gridPos": {"x": 12, "y": y, "w": 12, "h": 8},
              "targets": [target(f'kube_pod_status_phase{{{NS}}} == 1', "", instant=True)],
              "transformations": [{"id": "organize", "options": {
                  "excludeByName": {"Time": True, "Value": True, "__name__": True, "instance": True, "job": True, "uid": True},
                  "renameByName": {"pod": "Pod", "phase": "Phase", "namespace": "Namespace"}}}],
              "options": {"showHeader": True}})
    y += 8

    p.append(row("CPU", y)); y += 1
    p.append(ts("CPU usage per pod vs request & limit (millicores)", [
        target(f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{NS},{CTR}}}[1m])) * 1000', "{{pod}}", "A"),
        target(f'max(kube_pod_container_resource_requests{{{NS},resource="cpu"}}) * 1000', "request (per pod)", "B"),
        target(f'max(kube_pod_container_resource_limits{{{NS},resource="cpu"}}) * 1000', "limit (per pod)", "C"),
    ], 0, y, unit="none", dashed_refs=("B", "C"),
        desc="Actual CPU (cAdvisor) compared with the configured request and limit"))
    p.append(ts("CPU throttling (% of CFS periods throttled)", [
        target(f'100 * sum by (pod) (rate(container_cpu_cfs_throttled_periods_total{{{NS},{CTR}}}[1m])) '
               f'/ sum by (pod) (rate(container_cpu_cfs_periods_total{{{NS},{CTR}}}[1m]))', "{{pod}}"),
    ], 12, y, unit="percent",
        desc="High values mean the pod wants more CPU than its limit allows"))
    y += 8
    p.append(ts("CPU usage as % of request", [
        target(f'100 * sum by (pod) (rate(container_cpu_usage_seconds_total{{{NS},{CTR}}}[1m])) '
               f'/ sum by (pod) (kube_pod_container_resource_requests{{{NS},resource="cpu"}})', "{{pod}}"),
    ], 0, y, unit="percent", desc=">100% = using more than reserved (under-requested); <30% = over-requested"))
    p.append(ts("Total namespace CPU (cores)", [
        target(f'sum(rate(container_cpu_usage_seconds_total{{{NS},{CTR}}}[1m]))', "used", "A"),
        target(f'sum(kube_pod_container_resource_requests{{{NS},resource="cpu"}})', "requested", "B"),
        target(f'sum(kube_pod_container_resource_limits{{{NS},resource="cpu"}})', "limit", "C"),
    ], 12, y, unit="short", dashed_refs=("B", "C")))
    y += 8

    p.append(row("Memory", y)); y += 1
    p.append(ts("Memory working set per pod vs request & limit", [
        target(f'sum by (pod) (container_memory_working_set_bytes{{{NS},{CTR}}})', "{{pod}}", "A"),
        target(f'max(kube_pod_container_resource_requests{{{NS},resource="memory"}})', "request (per pod)", "B"),
        target(f'max(kube_pod_container_resource_limits{{{NS},resource="memory"}})', "limit (per pod)", "C"),
    ], 0, y, unit="bytes", dashed_refs=("B", "C"),
        desc="Working set is what the kernel counts against the memory limit (OOM-kill threshold)"))
    p.append(ts("Memory usage as % of limit", [
        target(f'100 * sum by (pod) (container_memory_working_set_bytes{{{NS},{CTR}}}) '
               f'/ sum by (pod) (kube_pod_container_resource_limits{{{NS},resource="memory"}})', "{{pod}}"),
    ], 12, y, unit="percent"))
    y += 8

    p.append(row("Application performance", y)); y += 1
    p.append(ts("Requests per second (/work) by pod", [
        target(f'sum by (pod) (rate(http_requests_total{{{NS},endpoint="/work"}}[1m]))', "{{pod}}", "A"),
        target(f'sum(rate(http_requests_total{{{NS},endpoint="/work"}}[1m]))', "total", "B"),
    ], 0, y, unit="reqps", desc="Shows how the Service spreads load across replicas"))
    p.append(ts("Response time percentiles (/work)", [
        target(f'histogram_quantile(0.50, sum by (le) (rate(http_request_duration_seconds_bucket{{{NS},endpoint="/work"}}[1m])))', "p50", "A"),
        target(f'histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{{{NS},endpoint="/work"}}[1m])))', "p95", "B"),
        target(f'histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{{{NS},endpoint="/work"}}[1m])))', "p99", "C"),
    ], 12, y, unit="s", desc="Server-side latency measured inside the app (excludes network/queueing in front of gunicorn)"))
    y += 8
    p.append(ts("HTTP status codes (req/s)", [
        target(f'sum by (status) (rate(http_requests_total{{{NS}}}[1m]))', "{{status}}"),
    ], 0, y, unit="reqps"))
    p.append(ts("In-flight requests per pod", [
        target(f'sum by (pod) (http_requests_in_flight{{{NS}}})', "{{pod}}"),
    ], 12, y, unit="short", desc="Requests queued/being processed; rises when a pod is saturated"))

    return {
        "uid": "kro-overview",
        "title": "Kubernetes Resource Optimization - Overview",
        "tags": ["kubernetes", "resources", "kro"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "editable": True,
        "refresh": "5s",
        "time": {"from": "now-30m", "to": "now"},
        "templating": {"list": [{
            "name": "namespace", "label": "Namespace", "type": "query", "datasource": DS,
            "query": {"query": "label_values(kube_pod_info, namespace)", "refId": "ns"},
            "definition": "label_values(kube_pod_info, namespace)",
            "current": {"text": "kro", "value": "kro"}, "refresh": 2, "includeAll": False, "multi": False,
        }]},
        "annotations": {"list": []},
        "panels": p,
    }


if __name__ == "__main__":
    out = Path(__file__).with_name("kro-dashboard.json")
    out.write_text(json.dumps(build(), indent=2) + "\n")
    print(f"wrote {out}")
