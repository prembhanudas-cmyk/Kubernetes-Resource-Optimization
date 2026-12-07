#!/usr/bin/env python3
"""Print the health of every Prometheus scrape target and a few sample queries.

Usage: prom_targets.py http://<minikube-ip>:30090 [--require job1,job2]
Exit code 1 if a required job has no healthy target (used by system tests).
"""
import argparse
import json
import sys
import urllib.parse
import urllib.request


def get(base, path, **params):
    url = f"{base.rstrip('/')}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--require", default="kro-app-pods,kubernetes-cadvisor,kube-state-metrics,prometheus")
    a = ap.parse_args()

    data = get(a.url, "/api/v1/targets")["data"]["activeTargets"]
    up_by_job = {}
    print(f"{'JOB':<22} {'HEALTH':<8} {'TARGET':<45} LAST ERROR")
    for t in sorted(data, key=lambda x: x["labels"].get("job", "")):
        job = t["labels"].get("job", "?")
        up_by_job.setdefault(job, 0)
        if t["health"] == "up":
            up_by_job[job] += 1
        print(f"{job:<22} {t['health']:<8} {t['scrapeUrl'][:45]:<45} {t.get('lastError', '')[:60]}")

    print("\nSample queries (live values):")
    for q in ['count(up{job="kro-app-pods"} == 1)',
              'sum(rate(container_cpu_usage_seconds_total{namespace="kro",container="app"}[1m]))',
              'sum(container_memory_working_set_bytes{namespace="kro",container="app"})',
              'kube_deployment_status_replicas_available{namespace="kro"}',
              'sum(http_requests_total{namespace="kro"})']:
        res = get(a.url, "/api/v1/query", query=q)["data"]["result"]
        vals = [r["value"][1] for r in res]
        print(f"  {q}\n    -> {vals if vals else 'no data'}")

    missing = [j for j in a.require.split(",") if j and up_by_job.get(j, 0) == 0]
    if missing:
        print(f"\nFAIL: no healthy target for job(s): {', '.join(missing)}")
        return 1
    print("\nPASS: all required jobs have healthy targets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
