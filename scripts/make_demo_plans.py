"""Precompute the web demo's plans: the optimiser's own output for one sample athlete per distance.

Run from the repository root:

    uv run python -m scripts.make_demo_plans

It builds the synthetic events fixture in a temporary directory, then plans each sample athlete
the way the API does: the request body is validated by the API's `ProfileRequest` and
`check_profile`, planned by `make_plan` in ε-mode at the API's default scale, passed through
JSON as the job store does, and mapped by `api.mapping.to_http_result`. It writes, under
`web/src/demo/`:

- `plans/<race id>.json`: the plan, as `GET /api/plans/{id}` returns it in `result`;
- `athletes.json`: each sample athlete's request body, by race id, for the plan page's line
  about the sample athlete;
- `rules.json`: the engine's `taper_steps` by event type, which the demo plans' checks read.

The output is deterministic. The one value that differs from run to run, the search's
wall-clock time (`search_meta.runtime_s`), is written as 0; the web app does not show it, and
this script prints the measured time instead.

This is a Python script at the repository root, not under `web/scripts/` (Node scripts run by
npm), because it needs the engine, the API package and the uv environment of the repository.
"""

from __future__ import annotations

import json
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from api.mapping import to_http_result
from api.schemas import PlanResultOut, ProfileRequest
from api.settings import Settings
from api.validation import check_profile
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import Config, load_config
from optimiser.events.db import open_db
from optimiser.events.fixture import build_fixture_db
from optimiser.planning.plan import make_plan
from optimiser.planning.result import PlanResult

OUT_DIR = Path(__file__).resolve().parents[1] / "web" / "src" / "demo"

# The 70.3 athlete is cli/examples/profile_703.json's (benchmarks, recent hours, ceiling and
# stratum) entered for the generic race. The three running races share one recreational runner
# (benchmark, gender and age group) whose recent volume, ceiling and block suit each distance.
# Every race is on Sunday 2027-04-25 and every block starts on a Monday.
#
# Block lengths and recent volumes were chosen by looking at the plans. At ε scale 2, close
# alternatives open with weeks of a single 30-50 min session (ε-mode's under-training, README
# "Status and limits"): the 70.3 athlete's own 16-week block gives 6 such weeks at a 5:30 goal,
# and the runner with 3 h of recent running gives 2-5 such weeks before a 12-week half
# marathon (ceilings of 6-8 h) and 5-10 before a 16-week marathon (7-9 h). That was before the
# week rules (decision TL-8): every full week outside the taper now trains at least 67 % of the
# recent hours, and the 10 km and half marathon plans hold that minimum for most of their weeks (the
# marathon's no longer does since the final pick became the fastest plan, decision TL-10).
SAMPLE_ATHLETES: dict[str, dict[str, Any]] = {
    "10k": {
        "goal_event_id": "10k",
        "goal_time_seconds": 2940,  # 49:00: a minute under the runner's recent 50:00
        "block_start_date": "2027-02-15",  # a 10-week block
        "race_date": "2027-04-25",
        "weekly_hours_ceiling": 6,  # up to 6 h a week, about twice the recent volume
        "gender": "female",  # the runner: a woman aged 35-39
        "age_group": "35-39",
        "benchmarks": {
            "run": {"ten_k_seconds": 3000},  # a recent 10 km in 50:00
        },
        "recent_weekly_hours": {
            "swim": 0,  # a runner: no swimming or cycling
            "bike": 0,
            "run": 2.5,  # about three short runs a week
        },
    },
    "half_marathon": {
        "goal_event_id": "half_marathon",
        "goal_time_seconds": 6900,  # 1:55:00, a steady target for a 50:00 10 km runner
        "block_start_date": "2027-02-01",  # a 12-week block
        "race_date": "2027-04-25",
        "weekly_hours_ceiling": 7,  # up to 7 h a week
        "gender": "female",  # the same runner
        "age_group": "35-39",
        "benchmarks": {
            "run": {"ten_k_seconds": 3000},  # the same 50:00 10 km
        },
        "recent_weekly_hours": {
            "swim": 0,
            "bike": 0,
            "run": 3.5,  # a little more running before a half-marathon block
        },
    },
    "marathon": {
        "goal_event_id": "marathon",
        "goal_time_seconds": 14400,  # 4:00:00, the classic first-marathon target
        "block_start_date": "2027-01-04",  # a 16-week block
        "race_date": "2027-04-25",
        "weekly_hours_ceiling": 9,  # up to 9 h a week
        "gender": "female",  # the same runner
        "age_group": "35-39",
        "benchmarks": {
            "run": {"ten_k_seconds": 3000},  # the same 50:00 10 km
        },
        "recent_weekly_hours": {
            "swim": 0,
            "bike": 0,
            "run": 4,  # the base a marathon block usually starts from
        },
    },
    "ironman_70_3": {
        "goal_event_id": "ironman_70_3",
        "goal_time_seconds": 19800,  # 5:30:00, within reach of these benchmarks
        "block_start_date": "2027-02-15",  # a 10-week block (profile_703.json has 16 weeks)
        "race_date": "2027-04-25",
        "weekly_hours_ceiling": 10,  # profile_703.json: up to 10 h a week
        "gender": "male",  # profile_703.json: a man aged 30-34
        "age_group": "30-34",
        "benchmarks": {
            "bike": {"ftp_watts": 250},  # profile_703.json: FTP 250 W
            "run": {"ten_k_seconds": 2700},  # profile_703.json: 10 km in 45:00
            "swim": {
                "css_400_seconds": 440,  # profile_703.json: 400 m in 7:20
                "css_200_seconds": 210,  # profile_703.json: 200 m in 3:30
            },
        },
        "recent_weekly_hours": {
            "swim": 1.5,  # profile_703.json: 1.5 h swimming,
            "bike": 4,  # 4 h cycling
            "run": 2.5,  # and 2.5 h running a week
        },
    },
}


def plan_as_api(
    body: dict[str, Any], session: Session, config: Config, eps_scale: float
) -> tuple[ProfileRequest, PlanResultOut, float]:
    """The request as the API validates it, its plan as the API serves it, and the seconds taken."""
    catalogue = load_catalogue()
    request = ProfileRequest.model_validate(body)
    profile = check_profile(request, session, config, catalogue)
    start = time.perf_counter()
    result = make_plan(profile, session, config, catalogue, mode="eps", eps_scale=eps_scale)
    seconds = time.perf_counter() - start
    stored = PlanResult.model_validate_json(result.model_dump_json())  # the job store's round trip
    return request, to_http_result(stored, config.value("eps_fitness_minutes")), seconds


def without_runtime(result: PlanResultOut) -> dict[str, Any]:
    data = result.model_dump(mode="json")
    data["search_meta"]["runtime_s"] = 0.0
    return data


def clock(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def summary(event_id: str, result: PlanResultOut, seconds: float) -> str:
    """One line per plan: outcome, then sessions and hours per full calendar week."""
    weeks: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0, 0])
    for day in result.days:
        week = weeks[day.date.isocalendar()[:2]]
        week[0] += 1
        if day.sport != "rest":
            week[1] += 1
            week[2] += day.duration_min
    full = [w for w in weeks.values() if w[0] == 7]
    sessions = sum(w[1] for w in full) / len(full)
    hours = sum(w[2] for w in full) / 60 / len(full)
    outcome = "on track" if result.qualified else "not reached"
    return (
        f"{event_id}: predicted {clock(result.predicted_finish_seconds)} against a goal of "
        f"{clock(result.goal_seconds)} ({outcome}); {sessions:.1f} sessions and {hours:.1f} h a "
        f"week over {len(full)} full weeks; planned in {seconds:.1f} s"
    )


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    config = load_config()
    eps_scale = Settings().eps_scale  # the API's default, not STRIDEOPT_EPS_SCALE
    athletes: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "events.sqlite3"
        build_fixture_db(db, config)
        engine = open_db(db, create=False)
        try:
            with Session(engine) as session:
                for event_id, body in SAMPLE_ATHLETES.items():
                    request, result, seconds = plan_as_api(body, session, config, eps_scale)
                    athletes[event_id] = request.model_dump(mode="json")
                    write_json(OUT_DIR / "plans" / f"{event_id}.json", without_runtime(result))
                    print(summary(event_id, result, seconds), flush=True)
        finally:
            engine.dispose()
    write_json(OUT_DIR / "athletes.json", athletes)
    # the config the demo's own checks read (demoPlans.test.ts), so they follow the engine's values
    write_json(OUT_DIR / "rules.json", {"taper_steps": config.value("taper_steps")})


if __name__ == "__main__":
    main()
