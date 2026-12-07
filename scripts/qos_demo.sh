#!/usr/bin/env bash
# Phase 5: deploy the three QoS variants, record their QoS class, compare
# requests/limits with real usage under load, and demonstrate a memory-limit OOM kill.
# Evidence: evidence/qos/
. "$(dirname "$0")/lib.sh"
require kubectl curl
cd "$PROJECT_ROOT"
NS=qos-demo
LOG=qos/qos_demo.txt
mkdir -p "$EVIDENCE_DIR/qos"; : >"$EVIDENCE_DIR/$LOG"

evidence "$LOG" kubectl apply -f k8s/qos/qos-demo.yaml
for d in qos-guaranteed qos-burstable qos-besteffort qos-memlimit; do
  kubectl -n "$NS" rollout status "deployment/$d" --timeout=180s
done

info "QoS class assigned by Kubernetes"
evidence "$LOG" kubectl -n "$NS" get pods -o custom-columns=\
POD:.metadata.name,QOS:.status.qosClass,CPU_REQ:.spec.containers[0].resources.requests.cpu,CPU_LIM:.spec.containers[0].resources.limits.cpu,MEM_REQ:.spec.containers[0].resources.requests.memory,MEM_LIM:.spec.containers[0].resources.limits.memory

# Save a machine-readable copy for the report generator
kubectl -n "$NS" get pods -o jsonpath='{range .items[*]}{.metadata.labels.app},{.status.qosClass},{.spec.containers[0].resources.requests.cpu},{.spec.containers[0].resources.limits.cpu},{.spec.containers[0].resources.requests.memory},{.spec.containers[0].resources.limits.memory}{"\n"}{end}' \
  | sed '1i deployment,qos_class,cpu_request,cpu_limit,mem_request,mem_limit' >"$EVIDENCE_DIR/qos/qos_classes.csv"

info "idle usage (kubectl top) - waiting 30s for metrics-server"
sleep 30
evidence "$LOG" kubectl -n "$NS" top pods || true

# Generate CPU load inside each pod for ~45 s (8 parallel request loops per pod),
# then sample usage. The Guaranteed pod should stop at 250m, Burstable at 500m,
# BestEffort is unlimited (bounded only by the node and by gunicorn's single worker process).
info "loading each pod for 45s and sampling CPU/memory"
for d in qos-guaranteed qos-burstable qos-besteffort; do
  kubectl -n "$NS" exec "deploy/$d" -- python -c "
import threading, time, urllib.request
end = time.time() + 45
def loop():
    while time.time() < end:
        try: urllib.request.urlopen('http://127.0.0.1:8080/work?type=cpu&iterations=200000', timeout=30).read()
        except Exception: pass
ts=[threading.Thread(target=loop) for _ in range(8)]; [t.start() for t in ts]; [t.join() for t in ts]
" >/dev/null 2>&1 &
done
echo "pod,cpu_m,mem_mi,sample_time" >"$EVIDENCE_DIR/qos/qos_usage_under_load.csv"
for i in 1 2 3; do
  sleep 15
  kubectl -n "$NS" top pods --no-headers | tee -a "$EVIDENCE_DIR/$LOG" | \
    awk -v t="$(date -Iseconds)" '{gsub("m","",$2); gsub("Mi","",$3); print $1","$2","$3","t}' \
    >>"$EVIDENCE_DIR/qos/qos_usage_under_load.csv" || true
done
wait || true

info "memory-limit demonstration: asking qos-memlimit (limit 96Mi) to allocate 200 MiB"
before=$(kubectl -n "$NS" get pod -l app=qos-memlimit -o jsonpath='{.items[0].status.containerStatuses[0].restartCount}')
kubectl -n "$NS" exec deploy/qos-memlimit -- python -c "
import urllib.request
try:
    print(urllib.request.urlopen('http://127.0.0.1:8080/work?type=memory&size_mb=200&hold_ms=2000', timeout=30).read())
except Exception as e:
    print('request failed:', e)
" 2>&1 | tee -a "$EVIDENCE_DIR/$LOG" || true
sleep 10
after=$(kubectl -n "$NS" get pod -l app=qos-memlimit -o jsonpath='{.items[0].status.containerStatuses[0].restartCount}')
reason=$(kubectl -n "$NS" get pod -l app=qos-memlimit -o jsonpath='{.items[0].status.containerStatuses[0].lastState.terminated.reason}')
echo "restartCount before=$before after=$after lastTerminationReason=${reason:-none}" | tee -a "$EVIDENCE_DIR/$LOG"
echo "restarts_before,restarts_after,last_termination_reason" >"$EVIDENCE_DIR/qos/oom_demo.csv"
echo "$before,$after,${reason:-none}" >>"$EVIDENCE_DIR/qos/oom_demo.csv"
evidence "$LOG" kubectl -n "$NS" describe pod -l app=qos-memlimit

ok "QoS demonstration complete - evidence in $EVIDENCE_DIR/qos/"
echo "Remove with: kubectl delete namespace $NS"
