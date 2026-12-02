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


JOBS: dict[str, Callable[[dict], dict]] = {"sleep": _sleep, "allocate": _allocate, "fail": _fail}


def main() -> None:
    request = json.loads(sys.stdin.read())
    job = JOBS.get(request["job"])
    if job is None:
        raise SystemExit(f"unknown job {request['job']!r}")
    result = job(request.get("params", {}))
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024   # kilobytes on Linux
    print(json.dumps({"runtime_s": result["runtime_s"], "peak_rss_mb": peak_mb, "result": result}))


if __name__ == "__main__":
    main()
