"""Synthetic workloads used to generate realistic, controllable resource usage.

cpu    - repeated SHA-256 hashing: pure CPU, scales linearly with `iterations`
memory - allocates `size_mb` MiB, touches every page so it is really resident,
         holds it briefly, then frees it
sleep  - waits `ms` milliseconds: simulates I/O-bound work (DB/API call) that
         uses almost no CPU
"""
import hashlib
import time


class ValidationError(ValueError):
    """Raised when a request parameter is missing or out of range."""


def parse_int(args, name: str, default: int, minimum: int, maximum: int) -> int:
    raw = args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValidationError(f"'{name}' must be an integer, got {raw!r}")
    if value < minimum or value > maximum:
        raise ValidationError(f"'{name}' must be between {minimum} and {maximum}, got {value}")
    return value


def cpu_work(iterations: int) -> dict:
    digest = b"kubernetes-resource-optimization"
    for _ in range(iterations):
        digest = hashlib.sha256(digest).digest()
    return {"iterations": iterations, "result": digest.hex()[:16]}


def memory_work(size_mb: int, hold_ms: int = 50) -> dict:
    size = size_mb * 1024 * 1024
    block = bytearray(size)
    # Write one byte per 4 KiB page so the OS actually commits the memory.
    for i in range(0, size, 4096):
        block[i] = 1
    time.sleep(hold_ms / 1000)
    touched = sum(block[i] for i in range(0, size, 4096 * 256))
    del block
    return {"allocated_mb": size_mb, "held_ms": hold_ms, "checksum": touched}


def sleep_work(ms: int) -> dict:
    time.sleep(ms / 1000)
    return {"slept_ms": ms}
