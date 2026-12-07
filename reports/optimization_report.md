# Resource Optimisation Report

Generated: 2026-12-07T04:17:03+00:00  
Input: `/home/prem/DEVOPS_PBL/results/experiments.csv` (7 measured configurations)

**MEASURED** recommendations are triggered by, and quote, numbers from your own test runs. **GENERAL** items are standard Kubernetes practice.

## Replica scaling (measured)

| replicas | rps | speedup | ideal_speedup | scaling_efficiency_pct | marginal_rps_gain_pct | time_per_request_ms | latency_change_pct_vs_base | p95_ms | error_pct | cpu_used_m | cpu_peak_m | cpu_peak_pct_of_limit | mem_peak_mi | total_cpu_used_m | node_cpu_used_pct |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 13.31 | 1.0 | 1.0 | 100.0 |  | 1502.17 | 0.0 | 2735 | 0.12 | 364.04 | 500.48 | 100.1 | 39.18 | 364.04 | 9.1 |
| 2 | 25.81 | 1.94 | 2.0 | 96.96 | 93.91 | 774.84 | -48.42 | 1549 | 0.0 | 321.24 | 500.0 | 100.0 | 39.35 | 642.48 | 16.06 |
| 3 | 40.77 | 3.06 | 3.0 | 102.1 | 57.96 | 490.6 | -67.34 | 1304 | 0.0 | 314.16 | 492.52 | 98.5 | 39.36 | 942.48 | 23.56 |
| 5 | 62.16 | 4.67 | 5.0 | 93.4 | 52.47 | 321.76 | -78.58 | 871 | 0.0 | 299.2 | 468.95 | 93.79 | 39.26 | 1496.0 | 37.4 |

## Measured recommendations

### [HIGH] CPU-01 - CPU limit is the binding constraint under load

In 7 configuration(s) (replica_scaling_r1_c100m-500m_m64Mi-256Mi, replica_scaling_r2_c100m-500m_m64Mi-256Mi, replica_scaling_r3_c100m-500m_m64Mi-256Mi, replica_scaling_r5_c100m-500m_m64Mi-256Mi, resource_profile_r2_c100m-250m_m64Mi-256Mi, resource_profile_r2_c250m-500m_m64Mi-256Mi, resource_profile_r2_c500m-1000m_m128Mi-256Mi) peak per-pod CPU reached 100.1% of the CPU limit and up to 82.5% of CFS periods were throttled. When a container hits its CPU limit the kernel throttles it, which shows up as higher response time.

**Action:** Raise the CPU limit or add replicas; compare the resource_profile runs to see which helps more.

### [HIGH] CPU-02-100-250 - CPU request of 100m is too low

Under load each pod used on average 159.1m CPU (159.1% of its 100m request, run resource_profile_r2_c100m-250m_m64Mi-256Mi). The scheduler only reserves the request, so it can place too many such pods on one node and they then compete for CPU.

**Action:** Increase requests.cpu to about 200m (measured average x 1.2).

### [HIGH] CPU-02-100-500 - CPU request of 100m is too low

Under load each pod used on average 364.0m CPU (364.0% of its 100m request, run replica_scaling_r1_c100m-500m_m64Mi-256Mi). The scheduler only reserves the request, so it can place too many such pods on one node and they then compete for CPU.

**Action:** Increase requests.cpu to about 450m (measured average x 1.2).

### [HIGH] REL-01-replica_scaling_r1_c100m-500m_m64Mi-256Mi - Failed requests in replica_scaling_r1_c100m-500m_m64Mi-256Mi

0.12% of requests failed or returned non-2xx.

**Action:** Check pod logs and events (kubectl -n kro get events) for this run's time window.

### [MEDIUM] LAT-01-replica_scaling_r1_c100m-500m_m64Mi-256Mi - p95 response time above 500 ms (replica_scaling_r1_c100m-500m_m64Mi-256Mi)

p95 was 2735.0 ms (mean 1502.2 ms) with 1 replica(s) at 500m CPU limit; per-pod CPU peaked at 100.1% of limit.

**Action:** Investigate: if CPU is at the limit, add replicas or raise the limit; otherwise look at request queuing (gunicorn threads) and the load generator.

### [MEDIUM] LAT-01-replica_scaling_r2_c100m-500m_m64Mi-256Mi - p95 response time above 500 ms (replica_scaling_r2_c100m-500m_m64Mi-256Mi)

p95 was 1549.0 ms (mean 774.8 ms) with 2 replica(s) at 500m CPU limit; per-pod CPU peaked at 100.0% of limit.

**Action:** Investigate: if CPU is at the limit, add replicas or raise the limit; otherwise look at request queuing (gunicorn threads) and the load generator.

### [MEDIUM] LAT-01-replica_scaling_r3_c100m-500m_m64Mi-256Mi - p95 response time above 500 ms (replica_scaling_r3_c100m-500m_m64Mi-256Mi)

p95 was 1304.0 ms (mean 490.6 ms) with 3 replica(s) at 500m CPU limit; per-pod CPU peaked at 98.5% of limit.

**Action:** Investigate: if CPU is at the limit, add replicas or raise the limit; otherwise look at request queuing (gunicorn threads) and the load generator.

### [MEDIUM] LAT-01-replica_scaling_r5_c100m-500m_m64Mi-256Mi - p95 response time above 500 ms (replica_scaling_r5_c100m-500m_m64Mi-256Mi)

p95 was 871.0 ms (mean 321.8 ms) with 5 replica(s) at 500m CPU limit; per-pod CPU peaked at 93.8% of limit.

**Action:** Investigate: if CPU is at the limit, add replicas or raise the limit; otherwise look at request queuing (gunicorn threads) and the load generator.

### [MEDIUM] LAT-01-resource_profile_r2_c100m-250m_m64Mi-256Mi - p95 response time above 500 ms (resource_profile_r2_c100m-250m_m64Mi-256Mi)

p95 was 9312.0 ms (mean 5155.1 ms) with 2 replica(s) at 250m CPU limit; per-pod CPU peaked at 100.0% of limit.

**Action:** Investigate: if CPU is at the limit, add replicas or raise the limit; otherwise look at request queuing (gunicorn threads) and the load generator.

### [MEDIUM] LAT-01-resource_profile_r2_c250m-500m_m64Mi-256Mi - p95 response time above 500 ms (resource_profile_r2_c250m-500m_m64Mi-256Mi)

p95 was 2082.0 ms (mean 931.5 ms) with 2 replica(s) at 500m CPU limit; per-pod CPU peaked at 100.1% of limit.

**Action:** Investigate: if CPU is at the limit, add replicas or raise the limit; otherwise look at request queuing (gunicorn threads) and the load generator.

### [MEDIUM] LAT-01-resource_profile_r2_c500m-1000m_m128Mi-256Mi - p95 response time above 500 ms (resource_profile_r2_c500m-1000m_m128Mi-256Mi)

p95 was 557.0 ms (mean 299.1 ms) with 2 replica(s) at 1000m CPU limit; per-pod CPU peaked at 99.2% of limit.

**Action:** Investigate: if CPU is at the limit, add replicas or raise the limit; otherwise look at request queuing (gunicorn threads) and the load generator.

### [MEDIUM] PRF-01 - Effect of CPU limit on throughput

With 2 replicas, raising the CPU limit from 250m to 1000m (4.0x) changed throughput by 1623.2% (3.9 -> 66.9 req/s) and mean response time from 5155.1 to 299.1 ms. Highest throughput: resource_profile_r2_c500m-1000m_m128Mi-256Mi; most requests per allocated CPU core: resource_profile_r2_c500m-1000m_m128Mi-256Mi (33.4 req/s per core).

**Action:** A larger CPU limit clearly helps: this workload is CPU-bound per pod.

### [MEDIUM] REP-01 - Run 5 replica(s) for this workload

5 replicas delivered 62.2 req/s, which is 100.0% of the best measured throughput (62.2 req/s at 5 replicas), with mean response time 321.8 ms. It is the smallest tested count that reaches 90% of peak throughput; p95 871.0 ms is still above the 500 ms target, so more replicas or more CPU per pod would be needed to meet it; no failed requests. Throughput was still rising at 5 replicas (the largest count tested), so the true optimum may be higher.

**Action:** kubectl -n kro scale deployment/kro-app --replicas=5

### [LOW] MEM-03-128-256 - Memory limit much larger than usage

Peak memory 39.1 Mi is only 15.3% of the 256 Mi limit for this workload.

**Action:** Review the allocation; a limit of about 64 Mi would still leave 50% headroom over the measured peak. Keep extra room if other endpoints (e.g. /work?type=memory) allocate more.

### [LOW] MEM-03-64-256 - Memory limit much larger than usage

Peak memory 39.4 Mi is only 15.4% of the 256 Mi limit for this workload.

**Action:** Review the allocation; a limit of about 64 Mi would still leave 50% headroom over the measured peak. Keep extra room if other endpoints (e.g. /work?type=memory) allocate more.

### [INFO] QOS-01 - QoS classes observed in the cluster

Kubernetes assigned: qos-besteffort -> BestEffort; qos-burstable -> Burstable; qos-guaranteed -> Guaranteed; qos-memlimit -> Burstable.

**Action:** Use the Guaranteed pattern for the production deployment if predictable latency matters.

### [INFO] REP-03 - Workload scales horizontally

At 5 replicas throughput was 4.67x the 1-replica baseline (scaling efficiency 93.4%).

**Action:** Horizontal scaling (more replicas / HPA) is an effective lever for this workload.

## General recommendations

### [INFO] GEN-01 - Automate replica count with an HPA

A HorizontalPodAutoscaler adds/removes replicas from observed CPU utilisation, so you do not need to hand-pick a fixed replica count.

**Action:** kubectl -n kro autoscale deployment kro-app --cpu-percent=70 --min=<recommended> --max=<node capacity>

### [INFO] GEN-02 - Base requests on measured usage, re-measure regularly

Requests should track real (p90-p95) usage plus headroom; usage changes with every release.

**Action:** Repeat these load tests after significant code changes.

### [INFO] GEN-03 - Avoid BestEffort pods for real services

BestEffort pods have no reservation and are evicted first under node pressure. Use Guaranteed (requests == limits) for latency-critical services and Burstable for the rest.

**Action:** Always set at least requests for cpu and memory.

### [INFO] GEN-04 - Single-node test environment

All replicas share one Minikube node, and the load generator runs on the same machine, so results show relative trends; absolute numbers will differ on a multi-node cluster.

**Action:** Validate final settings on the target cluster before production.
