#!/usr/bin/env bash
# Phase 4: start a local single-node Kubernetes cluster and enable Metrics Server.
# Tune for your laptop:  MINIKUBE_CPUS=4 MINIKUBE_MEMORY=6144 ./scripts/setup_minikube.sh
. "$(dirname "$0")/lib.sh"
require minikube kubectl docker

CPUS="${MINIKUBE_CPUS:-4}"
MEMORY="${MINIKUBE_MEMORY:-6144}"
DRIVER="${MINIKUBE_DRIVER:-docker}"

if minikube status >/dev/null 2>&1; then
  ok "minikube already running"
else
  info "starting minikube (driver=$DRIVER cpus=$CPUS memory=${MEMORY}MB)"
  evidence k8s/minikube_start.txt minikube start --driver="$DRIVER" --cpus="$CPUS" --memory="$MEMORY"
fi

info "enabling metrics-server addon"
evidence k8s/minikube_start.txt minikube addons enable metrics-server

info "waiting for metrics-server to become available (first run downloads its image - up to 6 min)"
if ! kubectl -n kube-system rollout status deployment/metrics-server --timeout=360s; then
  warn "metrics-server is not ready yet - diagnostic information:"
  kubectl -n kube-system get pods -l k8s-app=metrics-server -o wide || true
  kubectl -n kube-system describe pod -l k8s-app=metrics-server | tail -n 25 || true
  kubectl -n kube-system logs -l k8s-app=metrics-server --tail=15 || true
  die "metrics-server not ready (see above). Re-run 'make cluster' in a minute - it will not restart minikube."
fi

evidence k8s/cluster_info.txt kubectl get nodes -o wide
evidence k8s/cluster_info.txt kubectl version
ok "cluster ready - node IP: $(minikube_ip)"
