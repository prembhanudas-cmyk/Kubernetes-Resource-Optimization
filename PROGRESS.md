# Project Progress Checklist

Status: **all 11 phases implemented and verified on the project laptop (29 Nov 2026)**.
Evidence: `evidence/testing_report.csv` (20/20 system test cases PASS) and the per-case logs in `evidence/system_tests/`.

| # | Phase | Status | Evidence |
|---|---|---|---|
| 1 | Requirements & design | VERIFIED | `docs/architecture.png`, README |
| 2 | Flask application | VERIFIED | 58 pytest tests pass (TC02); 10/10 endpoint checks via Kubernetes (TC08) |
| 3 | Docker | VERIFIED | image built, container healthy, non-root uid 10001 (TC03, `evidence/docker/`) |
| 4 | Kubernetes deployment | VERIFIED | rollout, pods, Service, load balancing, self-healing (TC04-TC10, `evidence/k8s/`) |
| 5 | Resource management & QoS | VERIFIED | Guaranteed / Burstable / BestEffort + OOMKilled demo (TC15, `evidence/qos/`) |
| 6 | Monitoring | VERIFIED | Metrics Server, Prometheus targets UP, Grafana 20-panel dashboard (TC11-TC14, screenshots) |
| 7 | Load testing | VERIFIED | 7 configurations, 14,064 requests, `results/experiments.csv` (TC16) |
| 8 | Optimization engine | VERIFIED | recommendations from measured data, `reports/` (TC17) |
| 9 | Ansible | VERIFIED | syntax check, verify playbook, idempotency changed=0 (TC18-TC20) |
| 10 | Integration testing | VERIFIED | 20/20 PASS |
| 11 | Documentation | DONE | README, technical report (.docx), simple guide, presentations, speaking guide |

## Measured headline results
- 1 -> 5 replicas: 13.3 -> 62.2 requests/s (4.7x), mean response 1.5 s -> 0.32 s
- CPU limit 250m -> 1000m (2 replicas): 3.9 -> 66.9 requests/s (about 17x)
- Real failed requests: 1 of 14,064
- Recommendation: 5 replicas, CPU request ~450m (was 100m), memory limit ~64 Mi (was 256 Mi)

## Note on the load-test parser fix (29 Nov 2026)
Apache Benchmark's "Failed requests" count included Length mismatches and an inflated
exception counter, which are not real failures. The parser was corrected and the raw ab
output re-parsed (`load-testing/reparse_results.py`); the original CSV is kept as
`results/experiments.before_reparse.csv`.

## Optional
- Push to GitHub (README section 8); the report appendix then shows the repository URL.
