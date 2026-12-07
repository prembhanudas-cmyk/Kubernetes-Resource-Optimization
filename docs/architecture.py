"""Draws docs/architecture.png - the system architecture diagram.
Run: python3 docs/architecture.py
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

INK, INK2, SURFACE = "#0b0b0b", "#52514e", "#fcfcfb"
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
FILL = {"host": "#eef4fc", "k8s": "#fdf0ea", "mon": "#e9f7f1"}


def box(ax, x, y, w, h, title, sub="", fill="#ffffff", edge=INK2, bold=True):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                facecolor=fill, edgecolor=edge, linewidth=1.2))
    ax.text(x + w / 2, y + h / 2 + (0.13 if sub else 0), title, ha="center", va="center",
            fontsize=9.5, color=INK, weight="bold" if bold else "normal")
    if sub:
        ax.text(x + w / 2, y + h / 2 - 0.2, sub, ha="center", va="center", fontsize=7.5, color=INK2)


def zone(ax, x, y, w, h, label, fill, edge):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.2",
                                facecolor=fill, edgecolor=edge, linewidth=1.4, linestyle="--"))
    ax.text(x + 0.15, y + h - 0.25, label, fontsize=10, color=edge, weight="bold", va="top")


def arrow(ax, a, b, label="", color=INK2, rad=0.0, lx=0, ly=0):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=12, color=color, linewidth=1.3,
                                 connectionstyle=f"arc3,rad={rad}"))
    if label:
        ax.text((a[0] + b[0]) / 2 + lx, (a[1] + b[1]) / 2 + ly, label, fontsize=7.2, color=INK2,
                ha="center", va="center", backgroundcolor=SURFACE)


def draw(out: Path):
    fig, ax = plt.subplots(figsize=(13, 8.2), facecolor=SURFACE)
    ax.set_xlim(0, 16); ax.set_ylim(0, 10.6); ax.axis("off")

    zone(ax, 0.2, 0.3, 4.3, 9.4, "Developer laptop (host)", FILL["host"], BLUE)
    zone(ax, 4.9, 0.3, 10.9, 9.4, "Minikube - single-node Kubernetes cluster", FILL["k8s"], ORANGE)
    zone(ax, 10.1, 0.6, 5.5, 5.1, "namespace: monitoring", FILL["mon"], AQUA)

    # host side
    box(ax, 0.5, 8.1, 3.7, 0.9, "Git / GitHub", "source code, manifests, playbooks")
    box(ax, 0.5, 6.8, 3.7, 0.9, "Ansible", "playbooks 00-07: env, build, deploy, verify")
    box(ax, 0.5, 5.5, 3.7, 0.9, "Docker build", "Dockerfile -> kro-app:1.0.0")
    box(ax, 0.5, 4.2, 3.7, 0.9, "kubectl", "apply / scale / top")
    box(ax, 0.5, 2.9, 3.7, 0.9, "Apache Benchmark (ab)", "load tests -> results/*.csv")
    box(ax, 0.5, 1.6, 3.7, 0.9, "Optimisation engine", "Pandas: ab + kubectl top + Prometheus data")
    box(ax, 0.5, 0.5, 3.7, 0.8, "Browser", ":30300 Grafana  |  :30090 Prometheus", bold=False)

    # cluster side
    box(ax, 5.2, 8.1, 4.4, 1.0, "Kubernetes control plane", "API server, scheduler, controllers")
    box(ax, 5.2, 6.6, 4.4, 1.0, "Service kro-app (NodePort 30080)", "load-balances to ready pods")
    for i, x in enumerate((5.25, 6.75, 8.25)):
        box(ax, x, 4.75, 1.3, 1.3, f"Pod {i + 1}", "Flask +\nGunicorn", fill="#ffffff")
    ax.text(7.4, 4.45, "Deployment kro-app (namespace kro)  -  replicas 1/2/3/5,\nrequests 100m/64Mi, limits 500m/256Mi, probes",
            ha="center", va="top", fontsize=7.5, color=INK2)
    box(ax, 5.2, 2.2, 4.4, 1.0, "Kubelet + cAdvisor", "container CPU / memory / throttling")
    box(ax, 5.2, 0.7, 4.4, 1.0, "Metrics Server (addon)", "serves `kubectl top` to the laptop")
    box(ax, 10.3, 8.1, 5.2, 1.0, "ConfigMap kro-app-config", "env vars injected into the app pods (envFrom)")
    box(ax, 10.3, 6.6, 5.2, 1.0, "QoS demo (namespace qos-demo)", "Guaranteed / Burstable / BestEffort")
    box(ax, 10.4, 3.7, 2.4, 1.1, "Prometheus", "NodePort 30090, scrape every 5s")
    box(ax, 13.1, 3.7, 2.3, 1.1, "Grafana", "NodePort 30300")
    box(ax, 10.4, 1.0, 2.4, 1.1, "kube-state-metrics", "replicas, phase, limits")

    # flows (only the main paths; secondary relations are named in the box captions)
    arrow(ax, (2.35, 6.8), (2.35, 6.4))
    arrow(ax, (4.2, 7.25), (5.2, 8.45), "deploy", color=BLUE, lx=-0.05, ly=0.15)
    arrow(ax, (4.2, 4.65), (5.2, 8.2), "kubectl apply", color=BLUE, lx=-0.05, ly=-0.9)
    arrow(ax, (4.2, 3.35), (5.2, 6.85), "HTTP load", color=ORANGE, lx=0.05, ly=-0.5)
    arrow(ax, (7.4, 8.1), (7.4, 7.6))
    for x in (5.9, 7.4, 8.9):
        arrow(ax, (7.4, 6.6), (x, 6.05))
    arrow(ax, (9.55, 5.2), (10.4, 4.5), "/metrics", color=AQUA, lx=0.05, ly=0.3)
    arrow(ax, (9.6, 2.85), (10.4, 3.85), "cAdvisor", color=AQUA, lx=-0.1, ly=0.2)
    arrow(ax, (11.6, 2.1), (11.6, 3.7), color=AQUA)
    arrow(ax, (12.8, 4.25), (13.1, 4.25), color=AQUA)
    arrow(ax, (7.4, 2.2), (7.4, 1.7))
    arrow(ax, (2.35, 2.9), (2.35, 2.5))

    ax.text(8, 10.45, "Kubernetes Resource Optimization Platform - System Architecture", ha="center", va="top",
            fontsize=13, color=INK, weight="bold")
    fig.tight_layout()
    fig.savefig(out, dpi=170, facecolor=SURFACE)
    plt.close(fig)
    return out


if __name__ == "__main__":
    print(draw(Path(__file__).with_name("architecture.png")))
