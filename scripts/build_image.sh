#!/usr/bin/env bash
# Build the application image with the laptop's Docker and load it into Minikube.
# `minikube image load` works with every Minikube container runtime
# (containerd, docker, cri-o); the image is used with imagePullPolicy: IfNotPresent,
# so no registry is needed.
. "$(dirname "$0")/lib.sh"
require minikube docker
cd "$PROJECT_ROOT"

info "building $IMAGE with the host Docker daemon"
evidence k8s/build_image.txt docker build -t "$IMAGE" .
info "loading $IMAGE into minikube (runtime: $(minikube profile list -o json 2>/dev/null | python3 -c 'import sys,json;print(json.load(sys.stdin)["valid"][0]["Config"]["KubernetesConfig"]["ContainerRuntime"])' 2>/dev/null || echo unknown))"
evidence k8s/build_image.txt minikube image load --overwrite=true "$IMAGE"
if minikube image ls 2>/dev/null | grep -q "${IMAGE%%:*}:${IMAGE##*:}"; then
  minikube image ls 2>/dev/null | grep "${IMAGE%%:*}" | tee -a "$EVIDENCE_DIR/k8s/build_image.txt"
  ok "image $IMAGE available inside minikube"
else
  die "image $IMAGE not found inside minikube after loading"
fi
