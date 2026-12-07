"""Command-line entry point.

    python3 -m optimizer.engine                       # results/experiments.csv -> reports/
    python3 -m optimizer.engine --slo-p95-ms 300 --input results/experiments.csv --out reports
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

from . import report
from .analysis import DataError, Thresholds, load, replica_analysis
from .rules import generate

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None):
    ap = argparse.ArgumentParser(description="Kubernetes resource optimisation engine")
    ap.add_argument("--input", default=str(ROOT / "results" / "experiments.csv"))
    ap.add_argument("--qos", default=str(ROOT / "evidence" / "qos" / "qos_classes.csv"))
    ap.add_argument("--out", default=str(ROOT / "reports"))
    ap.add_argument("--slo-p95-ms", type=float, default=Thresholds.latency_slo_p95_ms)
    ap.add_argument("--no-charts", action="store_true")
    a = ap.parse_args(argv)

    t = Thresholds(latency_slo_p95_ms=a.slo_p95_ms)
    try:
        df = load(a.input)
    except DataError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    qos = pd.read_csv(a.qos) if Path(a.qos).exists() else None
    ra = replica_analysis(df)
    recs = generate(df, t, qos)
    out = Path(a.out)
    report.write(df, ra, recs, out, a.input, t)
    files = [] if a.no_charts else report.charts(df, ra, out / "charts")

    print(f"Analysed {len(df)} configurations from {a.input}\n")
    if len(ra):
        print(ra[["replicas", "rps", "speedup", "scaling_efficiency_pct", "time_per_request_ms",
                  "cpu_used_m", "cpu_peak_pct_of_limit"]].round(2).to_string(index=False))
        print()
    for r in recs:
        print(f"[{r.basis:<8}] [{r.severity.upper():<6}] {r.id}: {r.title}")
        print(f"    {r.detail}")
        print(f"    -> {r.action}\n")
    print(f"Wrote {out}/recommendations.json, optimization_report.md, replica_analysis.csv, config_analysis.csv"
          + (f" and {len(files)} charts" if files else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
