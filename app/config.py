"""Application configuration.

All settings come from environment variables so the same image can be
configured differently by Docker (-e) or Kubernetes (ConfigMap -> env).
Nothing secret lives here.
"""
import os


def _int(name: str, default: int, minimum: int = 0, maximum: int | None = None) -> int:
    """Read an integer env var, falling back to the default when it is invalid."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    if value < minimum:
        return default
    if maximum is not None and value > maximum:
        return maximum
    return value


class Config:
    """Settings read once at start-up."""

    APP_NAME = os.getenv("APP_NAME", "k8s-resource-optimizer-app")
    APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
    ENVIRONMENT = os.getenv("APP_ENV", "development")
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

    # Upper bounds for the /work endpoint. They stop a single request from
    # hanging a worker or exhausting the pod's memory by accident.
    MAX_CPU_ITERATIONS = _int("MAX_CPU_ITERATIONS", 2_000_000, minimum=1)
    DEFAULT_CPU_ITERATIONS = _int("DEFAULT_CPU_ITERATIONS", 20_000, minimum=1)
    MAX_MEMORY_MB = _int("MAX_MEMORY_MB", 256, minimum=1, maximum=4096)
    DEFAULT_MEMORY_MB = _int("DEFAULT_MEMORY_MB", 10, minimum=1)
    MAX_SLEEP_MS = _int("MAX_SLEEP_MS", 5_000, minimum=1)
    DEFAULT_SLEEP_MS = _int("DEFAULT_SLEEP_MS", 100, minimum=0)

    # Pod identity, injected by the Kubernetes Downward API (see deployment.yaml).
    POD_NAME = os.getenv("POD_NAME", os.getenv("HOSTNAME", "local"))
    POD_NAMESPACE = os.getenv("POD_NAMESPACE", "local")
    NODE_NAME = os.getenv("NODE_NAME", "local")
