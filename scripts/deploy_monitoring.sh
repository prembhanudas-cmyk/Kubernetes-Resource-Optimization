#!/usr/bin/env bash
# Phase 6: Prometheus + kube-state-metrics + Grafana (with dashboard).
. "$(dirname "$0")/lib.sh"
require kubectl minikube curl python3
cd "$PROJECT_ROOT"
LOG=monitoring/deploy_monitoring.txt

evidence "$LOG" kubectl apply -f monitoring/prometheus/prometheus.yaml
evidence "$LOG" kubectl apply -f monitoring/kube-state-metrics/kube-state-metrics.yaml

# Grafana admin credentials: generated once, stored only in a Kubernetes Secret.
if ! kubectl -n "$MON_NS" get secret grafana-admin >/dev/null 2>&1; then
  PASS="${GRAFANA_ADMIN_PASSWORD:-$(python3 -c 'import secrets;print(secrets.token_urlsafe(18))')}"
  kubectl -n "$MON_NS" create secret generic grafana-admin \
    --from-literal=admin-user=admin --from-literal=admin-password="$PASS" >/dev/null
  ok "created secret grafana-admin (password shown by scripts/access_info.sh)"
fi

python3 monitoring/grafana/build_dashboard.py >/dev/null
kubectl -n "$MON_NS" create configmap grafana-dashboards \
  --from-file=kro-dashboard.json=monitoring/grafana/kro-dashboard.json \
  --dry-run=client -o yaml | kubectl apply -f -
evidence "$LOG" kubectl apply -f monitoring/grafana/grafana.yaml
# restart so a changed dashboard ConfigMap is picked up immediately
kubectl -n "$MON_NS" rollout restart deployment/grafana >/dev/null

for d in prometheus kube-state-metrics grafana; do
  evidence "$LOG" kubectl -n "$MON_NS" rollout status "deployment/$d" --timeout=1200s
done
evidence "$LOG" kubectl -n "$MON_NS" get pods,svc -o wide

info "waiting for Prometheus targets to come up"
sleep 15
"$PY" scripts/prom_targets.py "$(prometheus_url)" | tee -a "$EVIDENCE_DIR/$LOG"
ok "monitoring deployed - Prometheus $(prometheus_url)  Grafana $(grafana_url)"
