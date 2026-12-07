#!/usr/bin/env bash
# Phase 4: deploy namespace, ConfigMap, Deployment and Service; verify.
. "$(dirname "$0")/lib.sh"
require kubectl minikube curl
cd "$PROJECT_ROOT"

LOG=k8s/deploy_app.txt
evidence "$LOG" kubectl apply -f k8s/app/
evidence "$LOG" kubectl -n "$APP_NS" rollout status deployment/kro-app --timeout=180s
want=$(kubectl -n "$APP_NS" get deploy kro-app -o jsonpath='{.spec.replicas}')
wait_for_endpoints "$want"
evidence "$LOG" kubectl -n "$APP_NS" get deploy,rs,pods,svc,endpoints -o wide
evidence "$LOG" kubectl -n "$APP_NS" get pods -l app=kro-app \
  -o custom-columns=POD:.metadata.name,QOS:.status.qosClass,CPU_REQ:.spec.containers[0].resources.requests.cpu,CPU_LIM:.spec.containers[0].resources.limits.cpu,MEM_REQ:.spec.containers[0].resources.requests.memory,MEM_LIM:.spec.containers[0].resources.limits.memory

URL=$(app_url)
info "calling $URL"
evidence "$LOG" curl -fsS "$URL/"
echo
evidence "$LOG" curl -fsS "$URL/work?type=cpu&iterations=10000"
echo
ok "application reachable at $URL"
