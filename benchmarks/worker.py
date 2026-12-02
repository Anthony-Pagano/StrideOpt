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


JOBS: dict[str, Callable[[dict], dict]] = {
    "sleep": _sleep, "allocate": _allocate, "fail": _fail, "chatty": _chatty}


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
