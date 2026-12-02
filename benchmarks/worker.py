"""Worker: read {"job", "params"} on stdin, run the job, print {"runtime_s", "peak_rss_mb", "result"}."""

from __future__ import annotations

import json
import resource
import sys
import time
from collections.abc import Callable


def _sleep(params: dict) -> dict:
    time.sleep(params["seconds"])
    return {"runtime_s": params["seconds"]}


def _allocate(params: dict) -> dict:
    buf = bytearray(int(params["mb"]) * 1024 * 1024)
    for i in range(0, len(buf), 4096):
        buf[i] = 1                      # touch every page so it is resident
    return {"runtime_s": 0.0}


def _fail(params: dict) -> dict:
    raise RuntimeError("deliberate failure")


def _chatty(params: dict) -> dict:
    print("hello")
    print("world")
    return {"runtime_s": 0.0, "said": "hello"}


def _search(params: dict) -> dict:
    """Build an instance, run one search, time only the search call."""
    from optimiser.model.toy import ToyEps
    from optimiser.search.batch import solve_batch
    from optimiser.search.brute_force import brute_force
    from optimiser.search.dp import solve

    from benchmarks.problems import physio_problem, toy_problem

    kind, engine = params["model"], params["engine"]
    days, k, scale = params["days"], params.get("k"), params.get("eps_scale")
    if kind == "toy":
        if k is None:
            raise ValueError("toy instances need k")
        problem, eps = toy_problem(days, k), None
        if scale is not None:
            eps = ToyEps(fitness=2.0 * scale, fatigue=2.0 * scale)
    elif kind == "physio":
        problem, model = physio_problem(days, k)
        eps = None if scale is None else model.default_eps(scale)
    else:
        raise ValueError(f"unknown model {kind!r}")
    if engine not in ("reference", "batch", "exact", "brute_force"):
        raise ValueError(f"unknown engine {engine!r}")
    if engine in ("reference", "batch") and eps is None:
        raise ValueError(f"engine {engine!r} needs eps_scale")
    if engine == "batch" and kind != "physio":
        raise ValueError("the batch engine needs the physio model")
    t0 = time.perf_counter()
    if engine == "reference":
        res = solve(problem, "eps", eps)
    elif engine == "batch":
        res = solve_batch(problem, eps)
    elif engine == "exact":
        res = solve(problem, "exact")
    else:
        res = brute_force(problem)
    runtime = time.perf_counter() - t0
    brute = engine == "brute_force"
    return {"runtime_s": runtime,
            "max_labels": None if brute else res.meta.max_labels,
            "total_labels": None if brute else int(sum(res.meta.labels_per_layer)),
            "qualified": res.qualified, "predicted_seconds": res.predicted_seconds,
            "total_cost": res.total_cost,
            "schedules_evaluated": res.meta.max_labels if brute else None}


def _eps_gap_case(params: dict) -> dict:
    from benchmarks.eps_gap import run_case
    return run_case(params)


def _plan_diagnostics(params: dict) -> dict:
    from benchmarks.diagnostics import plan_metrics
    return plan_metrics(params)


JOBS: dict[str, Callable[[dict], dict]] = {
    "sleep": _sleep, "allocate": _allocate, "fail": _fail, "chatty": _chatty, "search": _search,
    "eps_gap_case": _eps_gap_case, "plan_diagnostics": _plan_diagnostics}


def _peak_rss_mb() -> float:
    """This process's own peak resident memory (VmHWM is reset on exec; ru_maxrss is inherited from the parent)."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024   # kilobytes on Linux


def main() -> None:
    request = json.loads(sys.stdin.read())
    job = JOBS.get(request["job"])
    if job is None:
        raise SystemExit(f"unknown job {request['job']!r}")
    real_stdout, sys.stdout = sys.stdout, sys.stderr    # job output must not corrupt the protocol
    try:
        result = dict(job(request.get("params", {})))
    finally:
        sys.stdout = real_stdout
    runtime_s = result.pop("runtime_s")
    print(json.dumps({"runtime_s": runtime_s, "peak_rss_mb": _peak_rss_mb(), "result": result}))


if __name__ == "__main__":
    main()
