"""Write recommendations and charts (JSON, Markdown, CSV, PNG)."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

# Validated reference palette (light mode): categorical slots 1-3 + text tokens.
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"


def _style(ax, title, xlabel, ylabel):
    ax.set_title(title, loc="left", fontsize=12, color=INK, pad=10)
    ax.set_xlabel(xlabel, color=INK2)
    ax.set_ylabel(ylabel, color=INK2)
    ax.tick_params(colors=INK2)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.set_facecolor(SURFACE)


def charts(df: pd.DataFrame, ra: pd.DataFrame, outdir: Path) -> list:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    outdir.mkdir(parents=True, exist_ok=True)
    files = []
    if len(ra):
        x = ra["replicas"].astype(int)
        # 1. throughput
        fig, ax = plt.subplots(figsize=(7, 4), facecolor=SURFACE)
        ax.bar(x.astype(str), ra["rps"], color=BLUE, width=0.55)
        for xi, v in zip(x.astype(str), ra["rps"]):
            ax.annotate(f"{v:.1f}", (xi, v), ha="center", va="bottom", fontsize=9, color=INK, xytext=(0, 3),
                        textcoords="offset points")
        _style(ax, "Throughput by replica count (measured)", "Replicas", "Requests per second")
        fig.tight_layout(); f = outdir / "throughput_vs_replicas.png"; fig.savefig(f, dpi=150); plt.close(fig)
        files.append(f)
        # 2. latency
        fig, ax = plt.subplots(figsize=(7, 4), facecolor=SURFACE)
        ax.plot(x, ra["time_per_request_ms"], marker="o", color=BLUE, linewidth=2, markersize=7, label="mean")
        if "p95_ms" in ra and ra["p95_ms"].notna().any():
            ax.plot(x, ra["p95_ms"], marker="s", color=ORANGE, linewidth=2, markersize=7, label="p95")
        ax.set_xticks(x)
        ax.set_ylim(bottom=0)
        ax.legend(frameon=False, labelcolor=INK2)
        _style(ax, "Response time by replica count (measured)", "Replicas", "Milliseconds")
        fig.tight_layout(); f = outdir / "latency_vs_replicas.png"; fig.savefig(f, dpi=150); plt.close(fig)
        files.append(f)
        # 3. per-pod CPU vs request/limit
        if ra["cpu_used_m"].notna().any():
            r0 = df[df["experiment"] == "replica_scaling"].iloc[0]
            fig, ax = plt.subplots(figsize=(7, 4), facecolor=SURFACE)
            ax.plot(x, ra["cpu_used_m"], marker="o", color=BLUE, linewidth=2, markersize=7, label="avg used per pod")
            ax.plot(x, ra["cpu_peak_m"], marker="^", color=AQUA, linewidth=2, markersize=7, label="peak per pod")
            ax.axhline(r0["cpu_request_m"], color=INK2, linestyle="--", linewidth=1.2)
            ax.axhline(r0["cpu_limit_m"], color=INK, linestyle="--", linewidth=1.2)
            ax.annotate(f"request {r0['cpu_request_m']:.0f}m", (x.iloc[-1], r0["cpu_request_m"]), color=INK2,
                        fontsize=8, ha="right", va="bottom")
            ax.annotate(f"limit {r0['cpu_limit_m']:.0f}m", (x.iloc[-1], r0["cpu_limit_m"]), color=INK,
                        fontsize=8, ha="right", va="bottom")
            ax.set_xticks(x); ax.set_ylim(bottom=0)
            ax.legend(frameon=False, labelcolor=INK2, loc="lower left")
            _style(ax, "Per-pod CPU vs request and limit (measured)", "Replicas", "CPU (millicores)")
            fig.tight_layout(); f = outdir / "cpu_vs_request_limit.png"; fig.savefig(f, dpi=150); plt.close(fig)
            files.append(f)
        # 4. scaling efficiency
        fig, ax = plt.subplots(figsize=(7, 4), facecolor=SURFACE)
        ax.plot(x, ra["speedup"], marker="o", color=BLUE, linewidth=2, markersize=7, label="measured speed-up")
        ax.plot(x, ra["ideal_speedup"], color=INK2, linestyle="--", linewidth=1.2, label="ideal (linear)")
        ax.set_xticks(x); ax.set_ylim(bottom=0)
        ax.legend(frameon=False, labelcolor=INK2)
        _style(ax, "Scaling: measured vs ideal speed-up", "Replicas", "Speed-up vs smallest config")
        fig.tight_layout(); f = outdir / "scaling_efficiency.png"; fig.savefig(f, dpi=150); plt.close(fig)
        files.append(f)
    prof = df[df["experiment"] == "resource_profile"].sort_values("cpu_limit_m")
    if len(prof) >= 2:
        labels = [f"{int(r.cpu_request_m)}m/{int(r.cpu_limit_m)}m" for r in prof.itertuples()]
        fig, ax = plt.subplots(figsize=(7, 4), facecolor=SURFACE)
        ax.bar(labels, prof["rps"], color=BLUE, width=0.55)
        for xi, v in zip(labels, prof["rps"]):
            ax.annotate(f"{v:.1f}", (xi, v), ha="center", va="bottom", fontsize=9, color=INK, xytext=(0, 3),
                        textcoords="offset points")
        _style(ax, f"Throughput by CPU request/limit ({int(prof.iloc[0]['replicas'])} replicas, measured)",
               "CPU request / limit per pod", "Requests per second")
        fig.tight_layout(); f = outdir / "throughput_vs_cpu_profile.png"; fig.savefig(f, dpi=150); plt.close(fig)
        files.append(f)
    return files


def _md_table(df: pd.DataFrame) -> str:
    """Markdown table without the optional 'tabulate' dependency."""
    head = "| " + " | ".join(map(str, df.columns)) + " |"
    sep = "|" + "|".join("---" for _ in df.columns) + "|"
    rows = ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join([head, sep, *rows])


def write(df, ra, recs, outdir: Path, source: str, thresholds) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = {"generated_at": generated, "source": source, "thresholds": vars(thresholds),
               "configurations_analysed": int(len(df)),
               "recommendations": [r.to_dict() for r in recs]}
    (outdir / "recommendations.json").write_text(json.dumps(payload, indent=2, default=str))
    ra.to_csv(outdir / "replica_analysis.csv", index=False, float_format="%.2f")
    cols = ["experiment", "config_id", "replicas", "cpu_request_m", "cpu_limit_m", "mem_request_mi", "mem_limit_mi",
            "rps", "time_per_request_ms", "p95_ms", "error_pct", "cpu_used_m", "cpu_peak_m", "cpu_source",
            "cpu_used_pct_of_request", "cpu_peak_pct_of_limit", "mem_peak_mi", "mem_peak_pct_of_limit",
            "node_cpu_used_pct", "rps_per_core_limit"]
    df[[c for c in cols if c in df]].to_csv(outdir / "config_analysis.csv", index=False, float_format="%.2f")

    lines = ["# Resource Optimisation Report", "",
             f"Generated: {generated}  ", f"Input: `{source}` ({len(df)} measured configurations)", "",
             "**MEASURED** recommendations are triggered by, and quote, numbers from your own test runs. "
             "**GENERAL** items are standard Kubernetes practice.", ""]
    if len(ra):
        lines += ["## Replica scaling (measured)", "", _md_table(ra.round(2)), ""]
    for basis in ("MEASURED", "GENERAL"):
        group = [r for r in recs if r.basis == basis]
        if not group:
            continue
        lines += [f"## {basis.title()} recommendations", ""]
        for r in group:
            lines += [f"### [{r.severity.upper()}] {r.id} - {r.title}", "", r.detail, "", f"**Action:** {r.action}", ""]
    (outdir / "optimization_report.md").write_text("\n".join(lines))
    return payload
