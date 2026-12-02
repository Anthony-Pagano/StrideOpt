"""Run one measurement in a fresh subprocess; record run time and peak memory."""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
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


def scrub(text: str) -> str:
    """`text` with the repository path and the home directory replaced, so no user path is reported."""
    for path, name in ((str(REPO_ROOT), "<repo>"), (str(Path.home()), "~")):
        if path and path != "/":
            text = text.replace(path, name)
    return text


def _failure(note: str) -> Measurement:
    return Measurement(False, None, None, {}, scrub(note))


def measure(job: str, params: dict, timeout_s: float) -> Measurement:
    # The worker's temporary files go into a directory this process removes afterwards, so even a worker
    # killed at the timeout leaves nothing behind.
    with tempfile.TemporaryDirectory(prefix="bench-worker-") as tmp:
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "benchmarks.worker"], input=json.dumps({"job": job, "params": params}),
                capture_output=True, text=True, timeout=timeout_s, cwd=REPO_ROOT,
                env=os.environ | {"TMPDIR": tmp})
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


def linear_fit(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float, float] | None:
    """Least-squares line (slope, intercept, R²); None when every x is the same (no line is determined)."""
    x, y = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
    if x.size < 2 or np.all(x == x[0]):
        return None
    slope, intercept = np.polyfit(x, y, 1)
    ss_res = float(np.sum((y - (slope * x + intercept)) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = (1.0 if ss_res == 0 else 0.0) if ss_tot == 0 else 1 - ss_res / ss_tot
    return float(slope), float(intercept), r2


# Changes to these files do not change the code that was measured.
_GENERATED = ("benchmarks/report.md", "benchmarks/report.json")


def _git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, cwd=REPO_ROOT, timeout=10,
                              check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def uncommitted_changes(porcelain: str) -> bool:
    """Whether `git status --porcelain` output lists a tracked file other than the generated report."""
    for line in porcelain.splitlines():
        path = line[3:].split(" -> ")[-1].strip('"')
        if path and path not in _GENERATED:
            return True
    return False


def cpu_model(cpuinfo: str) -> str | None:
    """The first "model name" in /proc/cpuinfo text, or None."""
    for line in cpuinfo.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "model name" and value.strip():
            return value.strip()
    return None


def machine_info() -> dict:
    """The machine and code a run measured. No host name, user name or home path is recorded."""
    commit = (_git("rev-parse", "--short", "HEAD") or "").strip() or "unknown"
    status = _git("status", "--porcelain", "--untracked-files=no")
    try:
        cpu = cpu_model(Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        cpu = None
    return {"python": platform.python_version(), "numpy": np.__version__, "platform": platform.platform(),
            "processor": platform.processor(), "cpu_model": cpu, "cpu_count": os.cpu_count(),
            "commit": commit,
            # tracked files changed (staged or not) when the run started; untracked files are not counted
            "uncommitted_changes": None if status is None else uncommitted_changes(status),
            "date": date.today().isoformat()}
