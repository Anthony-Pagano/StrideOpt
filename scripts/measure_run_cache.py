"""Measure what the run cache saves: the first POST /api/plans/run (a miss) against repeats (hits).

Run from the repository root:

    uv run python -m scripts.measure_run_cache

For each case it builds the synthetic events fixture in a fresh temporary directory, starts a
fresh `uvicorn api.main:app` in server mode at the default eps scale with a scratch jobs
database, waits for /api/health (no warm-up request), times the first request, then 20
identical requests, each on a new connection (client-side wall time, including request
validation and JSON transfer), checks `X-StrideOpt-Cache` on every response, and stops the
server. The data is the synthetic fixture, not real race data.
"""

from __future__ import annotations

import json
import math
import os
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from optimiser.config.loader import load_config
from optimiser.events.fixture import build_fixture_db

ROOT = Path(__file__).resolve().parents[1]
REPEATS = 20
START = date(2027, 1, 4)
EXAMPLE = json.loads((ROOT / "cli" / "examples" / "profile_703.json").read_text(encoding="utf-8"))


def body(event: str, weeks: int, benchmarks: dict, recent: dict, goal: float, hours: float) -> dict:
    return {
        "goal_event_id": event, "goal_time_seconds": goal,
        "block_start_date": START.isoformat(),
        "race_date": (START + timedelta(weeks=weeks)).isoformat(),
        "weekly_hours_ceiling": hours, "gender": "male", "age_group": "30-34",
        "benchmarks": benchmarks, "recent_weekly_hours": recent,
    }


CASES = {
    "(a) generic 10 km, 10-week block": body(
        "10k", 10, {"run": {"ten_k_seconds": 3000}}, {"swim": 0, "bike": 0, "run": 3.0}, 2800, 6
    ),
    "(b) generic 70.3, 16-week block": body(
        "ironman_70_3", 16, EXAMPLE["benchmarks"], EXAMPLE["recent_weekly_hours"],
        EXAMPLE["goal_time_seconds"], EXAMPLE["weekly_hours_ceiling"],
    ),
}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def post(url: str, payload: dict) -> tuple[float, str]:
    request = urllib.request.Request(
        url, json.dumps(payload).encode(),
        {"content-type": "application/json", "connection": "close"},  # a new connection each time
    )
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=300) as r:
        r.read()
        elapsed = time.perf_counter() - started
        return elapsed, r.headers["X-StrideOpt-Cache"]


def measure(payload: dict) -> tuple[float, list[float]]:
    with tempfile.TemporaryDirectory(prefix="strideopt-measure-") as tmp:
        events = Path(tmp) / "events.sqlite3"
        build_fixture_db(events, load_config())
        port = free_port()
        env = {
            **os.environ, "STRIDEOPT_MODE": "server", "STRIDEOPT_EVENTS_DB": str(events),
            "STRIDEOPT_JOBS_DB": str(Path(tmp) / "jobs.sqlite3"),
        }
        env.pop("STRIDEOPT_EPS_SCALE", None)  # the default scale (2)
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "api.main:app", "--port", str(port),
             "--host", "127.0.0.1", "--log-level", "warning"],
            cwd=ROOT, env=env,
        )
        try:
            base = f"http://127.0.0.1:{port}"
            deadline = time.monotonic() + 60
            while True:
                try:
                    urllib.request.urlopen(f"{base}/api/health", timeout=2).read()
                    break
                except OSError:
                    if server.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("the server did not start") from None
                    time.sleep(0.2)
            miss, header = post(f"{base}/api/plans/run", payload)
            assert header == "miss", f"first request was {header!r}"
            hits = []
            for _ in range(REPEATS):
                elapsed, header = post(f"{base}/api/plans/run", payload)
                assert header == "hit", f"repeat was {header!r}"
                hits.append(elapsed)
            return miss, hits
        finally:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def main() -> None:
    print(f"machine: {cpu_model()}, {os.cpu_count()} logical CPUs, {platform.platform()}, "
          f"Python {platform.python_version()}")
    print("data: synthetic fixture events database (not real race data); server mode, eps scale 2")
    print(f"each case: fresh server, no warm-up, first request, then {REPEATS} identical "
          "requests on new connections; client-side wall time")
    for name, payload in CASES.items():
        miss, hits = measure(payload)
        print(f"{name}: miss {miss:.4f} s; hits median {statistics.median(hits):.4f} s, "
              f"p95 {p95(hits):.4f} s")


if __name__ == "__main__":
    main()
