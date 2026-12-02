"""Shared helpers for the API tests, imported by name (`from api_fixtures import ...`)."""

from __future__ import annotations

import json
import signal
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from api.schemas import JobStatusOut

EXAMPLE_PROFILE = Path(__file__).resolve().parents[2] / "cli" / "examples" / "profile_703.json"

# The API contract's example profile, with the event id swapped for the fixture event.
CONTRACT_PROFILE: dict[str, Any] = {
    "goal_event_id": "synthetic-703",
    "goal_time_seconds": 25200,
    "block_start_date": "2027-01-04",
    "race_date": "2027-04-25",
    "weekly_hours_ceiling": 10,
    "gender": "male",
    "age_group": "30-34",
    "benchmarks": {
        "bike": {"ftp_watts": 250, "twenty_min_power_watts": None},
        "run": {"five_k_seconds": 1260, "ten_k_seconds": None},
        "swim": {"css_400_seconds": 400, "css_200_seconds": 190},
    },
    "recent_weekly_hours": {"swim": 1.5, "bike": 4.0, "run": 3.0},
}

TERMINAL = ("done", "failed")


def sigint_ignored() -> bool:
    """Run in a pool worker: is SIGINT ignored there? (top-level, so it pickles)"""
    return signal.getsignal(signal.SIGINT) == signal.SIG_IGN


def engine_profile_json(days: int = 7, **changes: Any) -> str:
    """The engine-style 70.3 example profile with a block of `days` days, as JSON."""
    data = json.loads(EXAMPLE_PROFILE.read_text(encoding="utf-8"))
    start = date.fromisoformat(data["block_start_date"])
    data["race_date"] = (start + timedelta(days=days)).isoformat()
    data.update(changes)
    return json.dumps(data)


def profile_body(**changes: Any) -> dict[str, Any]:
    """The contract example POST body, with a 1-week block unless `race_date` is overridden."""
    data = json.loads(json.dumps(CONTRACT_PROFILE))
    start = date.fromisoformat(data["block_start_date"])
    data["race_date"] = (start + timedelta(days=7)).isoformat()
    data.update(changes)
    return data


def wait_for(
    client: Any, job_id: str, timeout_s: float = 90, *, seen: list[dict] | None = None
) -> dict:
    """Poll GET /api/plans/{job_id} every 0.2 s until the job finishes; return the last body.

    Every poll is validated against JobStatusOut. Each body is appended to `seen`, if given.
    """
    deadline = time.monotonic() + timeout_s
    while True:
        r = client.get(f"/api/plans/{job_id}")
        assert r.status_code == 200, r.text
        body = r.json()
        JobStatusOut.model_validate(body)
        if seen is not None:
            seen.append(body)
        if body["status"] in TERMINAL:
            return body
        if time.monotonic() > deadline:
            raise AssertionError(f"job {job_id} still {body['status']} after {timeout_s} s")
        time.sleep(0.2)
