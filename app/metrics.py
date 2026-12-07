"""A small, thread-safe Prometheus metrics registry.

Prometheus scrapes plain text in the "exposition format"
(https://prometheus.io/docs/instrumenting/exposition_formats/). We implement
the three metric types the project needs (counter, gauge, histogram) directly,
so the app has no extra dependency and every line of /metrics can be explained.

Note: metrics live in process memory. Gunicorn is therefore run with ONE
worker process and several threads per pod (see gunicorn.conf.py); we scale
by adding pods (replicas), which is exactly what the project measures.
"""
import os
import resource
import threading
import time

DEFAULT_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _fmt_labels(names, values, extra=None) -> str:
    pairs = [f'{n}="{_escape(v)}"' for n, v in zip(names, values)]
    if extra:
        pairs.extend(f'{k}="{_escape(v)}"' for k, v in extra)
    return "{" + ",".join(pairs) + "}" if pairs else ""


def _fmt_num(v: float) -> str:
    if v == float("inf"):
        return "+Inf"
    if float(v).is_integer():
        return str(int(v))
    return repr(float(v))


class _Metric:
    kind = ""

    def __init__(self, name, help_text, labelnames=()):
        self.name = name
        self.help = help_text
        self.labelnames = tuple(labelnames)
        self._lock = threading.Lock()

    def _key(self, labels):
        if set(labels) != set(self.labelnames):
            raise ValueError(f"{self.name}: expected labels {self.labelnames}, got {tuple(labels)}")
        return tuple(str(labels[n]) for n in self.labelnames)

    def header(self):
        return [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} {self.kind}"]


class Counter(_Metric):
    kind = "counter"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._values = {}

    def inc(self, amount=1.0, **labels):
        if amount < 0:
            raise ValueError("counters can only increase")
        key = self._key(labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + amount

    def get(self, **labels):
        with self._lock:
            return self._values.get(self._key(labels), 0.0)

    def render(self):
        lines = self.header()
        with self._lock:
            for key, v in sorted(self._values.items()):
                lines.append(f"{self.name}{_fmt_labels(self.labelnames, key)} {_fmt_num(v)}")
        return lines


class Gauge(_Metric):
    kind = "gauge"

    def __init__(self, *a, fn=None, **kw):
        super().__init__(*a, **kw)
        self._values = {}
        self._fn = fn  # optional callback evaluated at scrape time

    def set(self, value, **labels):
        with self._lock:
            self._values[self._key(labels)] = float(value)

    def inc(self, amount=1.0, **labels):
        key = self._key(labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + amount

    def dec(self, amount=1.0, **labels):
        self.inc(-amount, **labels)

    def get(self, **labels):
        with self._lock:
            return self._values.get(self._key(labels), 0.0)

    def render(self):
        lines = self.header()
        if self._fn is not None:
            lines.append(f"{self.name} {_fmt_num(self._fn())}")
            return lines
        with self._lock:
            for key, v in sorted(self._values.items()):
                lines.append(f"{self.name}{_fmt_labels(self.labelnames, key)} {_fmt_num(v)}")
        return lines


class Histogram(_Metric):
    kind = "histogram"

    def __init__(self, *a, buckets=DEFAULT_BUCKETS, **kw):
        super().__init__(*a, **kw)
        self.buckets = tuple(sorted(buckets)) + (float("inf"),)
        self._data = {}  # key -> [bucket_counts..., sum, count]

    def observe(self, value, **labels):
        key = self._key(labels)
        with self._lock:
            d = self._data.setdefault(key, [0] * len(self.buckets) + [0.0, 0])
            for i, upper in enumerate(self.buckets):
                if value <= upper:
                    d[i] += 1  # cumulative buckets
            d[-2] += value
            d[-1] += 1

    def get_count(self, **labels):
        with self._lock:
            d = self._data.get(self._key(labels))
            return d[-1] if d else 0

    def render(self):
        lines = self.header()
        with self._lock:
            for key, d in sorted(self._data.items()):
                for i, upper in enumerate(self.buckets):
                    lbl = _fmt_labels(self.labelnames, key, [("le", _fmt_num(upper))])
                    lines.append(f"{self.name}_bucket{lbl} {d[i]}")
                base = _fmt_labels(self.labelnames, key)
                lines.append(f"{self.name}_sum{base} {_fmt_num(d[-2])}")
                lines.append(f"{self.name}_count{base} {d[-1]}")
        return lines


def _rss_bytes() -> float:
    """Current resident memory of this process (Linux /proc), else peak RSS."""
    try:
        with open("/proc/self/statm") as fh:
            pages = int(fh.read().split()[1])
        return float(pages * os.sysconf("SC_PAGE_SIZE"))
    except (OSError, ValueError, IndexError):
        # ru_maxrss is KiB on Linux, bytes on macOS; only used as a fallback.
        return float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024)


def _cpu_seconds() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


class Registry:
    def __init__(self):
        self._metrics = []

    def register(self, metric):
        self._metrics.append(metric)
        return metric

    def render(self) -> str:
        lines = []
        for m in self._metrics:
            lines.extend(m.render())
        return "\n".join(lines) + "\n"


class AppMetrics:
    """All metrics exported by the application."""

    def __init__(self, app_name: str, version: str, pod: str):
        self.start_time = time.time()
        r = self.registry = Registry()
        self.requests_total = r.register(Counter(
            "http_requests_total", "Total HTTP requests handled.", ("method", "endpoint", "status")))
        self.request_duration = r.register(Histogram(
            "http_request_duration_seconds", "HTTP request latency in seconds.", ("method", "endpoint")))
        self.in_flight = r.register(Gauge(
            "http_requests_in_flight", "Requests currently being processed."))
        self.work_total = r.register(Counter(
            "app_work_operations_total", "Workload operations executed.", ("type",)))
        self.work_duration = r.register(Histogram(
            "app_work_duration_seconds", "Time spent doing synthetic work.", ("type",)))
        self.info = r.register(Gauge(
            "app_info", "Static application information.", ("app", "version", "pod")))
        self.info.set(1, app=app_name, version=version, pod=pod)
        r.register(Gauge("process_resident_memory_bytes", "Resident memory size in bytes.", fn=_rss_bytes))
        r.register(Gauge("process_cpu_seconds_total", "Total user+system CPU time in seconds.", fn=_cpu_seconds))
        r.register(Gauge("process_start_time_seconds", "Start time of the process (unix epoch).",
                         fn=lambda: self.start_time))
        r.register(Gauge("app_uptime_seconds", "Seconds since the app started.",
                         fn=lambda: time.time() - self.start_time))

    def render(self) -> str:
        return self.registry.render()
