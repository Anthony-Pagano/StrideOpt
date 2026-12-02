"""Run one measurement in a fresh subprocess; record run time and peak memory."""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Measurement:
    ok: bool
    runtime_s: float | None
    peak_rss_mb: float | None
    result: dict = field(default_factory=dict)
    note: str = ""


def _failure(note: str) -> Measurement:
    return Measurement(False, None, None, {}, note)


def measure(job: str, params: dict, timeout_s: float) -> Measurement:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "benchmarks.worker"], input=json.dumps({"job": job, "params": params}),
            capture_output=True, text=True, timeout=timeout_s, cwd=REPO_ROOT)
    except subprocess.TimeoutExpired:   # subprocess.run kills the child before raising
        return _failure(f"timed out after {timeout_s:g} s")
    if proc.returncode != 0:
        lines = [ln.strip() for ln in proc.stderr.splitlines() if ln.strip()]
        return _failure("failed: " + (lines[-1] if lines else f"exit code {proc.returncode}"))
    try:
        out = json.loads(proc.stdout)
        return Measurement(True, float(out["runtime_s"]), float(out["peak_rss_mb"]), out["result"], "")
    except (ValueError, KeyError, TypeError):
        return _failure("failed: unreadable worker output")


def linear_fit(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float, float]:
    x, y = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    ss_res = float(np.sum((y - (slope * x + intercept)) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = (1.0 if ss_res == 0 else 0.0) if ss_tot == 0 else 1 - ss_res / ss_tot
    return float(slope), float(intercept), r2


def machine_info() -> dict:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                cwd=REPO_ROOT, timeout=10, check=True).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        commit = "unknown"
    return {"python": platform.python_version(), "platform": platform.platform(),
            "processor": platform.processor(), "cpu_count": os.cpu_count(),
            "commit": commit, "date": date.today().isoformat()}
