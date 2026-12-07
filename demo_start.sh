#!/usr/bin/env bash
# Demo day: run this once after the laptop starts. It starts Kubernetes,
# waits until everything is ready, and prints the links + Grafana password.
cd "$(dirname "$0")"
echo "1/4  Starting Kubernetes (minikube)... (1-3 minutes)"
minikube status >/dev/null 2>&1 || minikube start || { echo "minikube did not start - is Docker running? try: sudo systemctl start docker"; exit 1; }
echo "2/4  Waiting for the app and monitoring pods..."
for d in kro/kro-app monitoring/prometheus monitoring/kube-state-metrics monitoring/grafana; do
  kubectl -n "${d%/*}" rollout status "deployment/${d#*/}" --timeout=600s >/dev/null && echo "     OK  ${d#*/}"
done
echo "3/4  Checking the app answers..."
IP=$(minikube ip)
curl -fsS "http://$IP:30080/health" >/dev/null && echo "     OK  app is answering" || echo "     app not answering yet - wait 30s and run ./demo_start.sh again"
echo "4/4  Your links:"
echo
echo "     App        : http://$IP:30080"
echo "     Prometheus : http://$IP:30090/targets"
echo "     Grafana    : http://$IP:30300"
echo "     Grafana user: admin"
echo "     Grafana password: $(kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d)"
echo
echo "READY FOR DEMO"
