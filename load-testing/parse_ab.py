#!/usr/bin/env python3
"""Parse Apache Benchmark (ab) text output into a dictionary / JSON.

Usage: parse_ab.py <ab-output.txt>     -> prints JSON
"""
import json
import re
import sys

_PATTERNS = {
    "concurrency": r"^Concurrency Level:\s+(\d+)",
    "duration_s": r"^Time taken for tests:\s+([\d.]+) seconds",
    "requests_completed": r"^Complete requests:\s+(\d+)",
    "failed_requests": r"^Failed requests:\s+(\d+)",
    "non_2xx": r"^Non-2xx responses:\s+(\d+)",
    "rps": r"^Requests per second:\s+([\d.]+)",
    "time_per_request_ms": r"^Time per request:\s+([\d.]+) \[ms\] \(mean\)$",
    "time_per_request_all_ms": r"^Time per request:\s+([\d.]+) \[ms\] \(mean, across all concurrent requests\)",
    "transfer_kbps": r"^Transfer rate:\s+([\d.]+)",
}
_BREAKDOWN = re.compile(r"\(Connect: (\d+), Receive: (\d+), Length: (\d+), Exceptions: (\d+)\)")
_PERCENTILE = re.compile(r"^\s+(50|66|75|80|90|95|98|99|100)%\s+(\d+)")
_TOTAL = re.compile(r"^Total:\s+(\d+)\s+(\d+)\s+([\d.]+)\s+(\d+)\s+(\d+)")


class AbParseError(ValueError):
    pass


def parse(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        for key, pat in _PATTERNS.items():
            m = re.match(pat, line)
            if m:
                v = m.group(1)
                out[key] = float(v) if "." in v else int(v)
        m = _BREAKDOWN.search(line)
        if m:
            out["failed_connect"], out["failed_receive"], out["failed_length"], out["failed_exceptions"] = map(int, m.groups())
        m = _PERCENTILE.match(line)
        if m:
            pct, ms = m.groups()
            out["max_ms" if pct == "100" else f"p{pct}_ms"] = int(ms)
        m = _TOTAL.match(line)
        if m:
            out["min_ms"] = int(m.group(1))
            out["mean_total_ms"] = int(m.group(2))
    required = ("requests_completed", "rps", "time_per_request_ms", "failed_requests")
    missing = [k for k in required if k not in out]
    if missing:
        raise AbParseError(f"not a complete ab report, missing: {', '.join(missing)}")
    out.setdefault("non_2xx", 0)
    for k in ("failed_connect", "failed_receive", "failed_length", "failed_exceptions"):
        out.setdefault(k, 0)
    # ab's "Failed requests" total mixes in two things that are NOT failed requests:
    #  * Length: the body size differed from the first response. Our JSON contains the
    #    pod name and duration, so sizes vary although every response is HTTP 200.
    #  * Exceptions: an internal counter that ab's -r (keep going) loop can inflate far
    #    beyond the number of requests sent.
    # Real failures = requests that could not connect or whose response could not be read.
    # Server errors (5xx) are counted separately in non_2xx.
    out["failed_ab_reported"] = out["failed_requests"]
    out["failed_requests"] = out["failed_connect"] + out["failed_receive"]
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8", errors="replace") as fh:
        print(json.dumps(parse(fh.read()), indent=2))
