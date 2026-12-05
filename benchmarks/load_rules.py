"""Benchmark 6: the training-load regression cases and the acute:chronic ratio of their plans (spec §6.3, §7.2.1).

The five athletes of the training-load rules design ("Test cases") are defined here, once: the integration tests
(`tests/integration/test_training_rules.py`) import them, the ratio replay and the planning helper from this
module, and the report plans them with the production configuration at the API's ε scale.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from benchmarks.harness import measure

EPS_SCALE = 2.0                         # the API's ε scale (api/settings.py)
# A reporting threshold, not a modelling value: a day is counted "at the cap" when its largest acute:chronic
# ratio is at least this fraction of acwr_max.
AT_CAP_FRACTION = 0.99

EXAMPLE_PROFILE = Path(__file__).resolve().parents[1] / "cli" / "examples" / "profile_703.json"
EXAMPLE = json.loads(EXAMPLE_PROFILE.read_text())

# The owner's 3:30 marathon test: the owner's own profile is not in the repository, so this is a recreational runner
# like it (10 km in 47:00, 4 h of running a week, a 16-week block, an 8-hour ceiling).
MARATHON = {"goal_event_id": "synthetic-marathon", "goal_time_seconds": 12600, "block_start_date": "2027-01-04",
            "race_date": "2027-04-25", "weekly_hours_ceiling": 8, "gender": "M", "age_group": "30-34",
            "benchmarks": {"run": {"ten_k_seconds": 2820}}, "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 4}}
# A beginner: no recent training in any sport and only a 30:00 5 km, before the 16-week 70.3.
BEGINNER = EXAMPLE | {"goal_time_seconds": 21600, "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0},
                      "benchmarks": {"bike": None, "swim": None, "run": {"five_k_seconds": 1800}}}
# An impossible goal: a 50:00 10 km runner aiming at a 1:20:00 half marathon on a Wednesday (one taper step, split
# across two calendar weeks).
IMPOSSIBLE = {"goal_event_id": "synthetic-half-marathon", "goal_time_seconds": 4800, "block_start_date": "2027-01-25",
              "race_date": "2027-04-21", "weekly_hours_ceiling": 7, "gender": "F", "age_group": "35-39",
              "benchmarks": {"run": {"ten_k_seconds": 3000}}, "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 3.5}}
# A high-volume athlete: 16 recent hours against the example's 10-hour ceiling (0.67 x 16 h = 10.7 h).
HIGH_VOLUME = EXAMPLE | {"recent_weekly_hours": {"swim": 3, "bike": 9, "run": 4}}
# Athletes whose starting fatigue is too high to train their minimum in week 1, at the live site's 20-hour cap.
TRIATHLETE_28H = EXAMPLE | {"recent_weekly_hours": {"swim": 5, "bike": 15, "run": 8}, "weekly_hours_ceiling": 20}
RUNNER_24H = MARATHON | {"recent_weekly_hours": {"swim": 0, "bike": 0, "run": 24}, "weekly_hours_ceiling": 20}

# The five regression cases, in the order the tests and the report list them.
CASES: dict[str, dict] = {"marathon": MARATHON, "beginner": BEGINNER, "70.3": EXAMPLE, "impossible": IMPOSSIBLE,
                          "high volume": HIGH_VOLUME}
# --quick plans these: all five fit in the quick run's budget (about 17 s together, measured 2026-12-05).
QUICK_CASES = tuple(CASES)


def plan_case(body: dict, db, config=None, eps_scale: float = EPS_SCALE):
    """The plan as the API makes it, with the search problem and model it was made from: (result, problem, model)."""
    from sqlalchemy.orm import Session

    from optimiser.catalogue.schema import load_catalogue
    from optimiser.config.loader import load_config
    from optimiser.events.db import open_db
    from optimiser.model.physio_v1 import PhysioModelV1
    from optimiser.planning.plan import build_problem, make_plan
    from optimiser.profile.prepare import prepare_inputs
    from optimiser.profile.schema import Profile

    config = config or load_config()
    catalogue = load_catalogue()
    engine = open_db(db, create=False)
    try:
        with Session(engine) as session:
            profile = Profile.model_validate(body)
            result = make_plan(profile, session, config, catalogue, eps_scale=eps_scale)
            inputs = prepare_inputs(profile, session, config, catalogue)
    finally:
        engine.dispose()
    model = PhysioModelV1(inputs, config)
    return result, build_problem(inputs, model, config), model


def max_ratios(problem, model, result, config) -> list[float]:
    """The largest acute:chronic ratio over the fatigue components, for each day of the plan (spec §6.3): the
    fatigue after the day's step over the steady-state fatigue of the chronic load before it (or acwr_floor)."""
    by_id = {w.id: w for w in problem.workouts}
    floors = [config.value("acwr_floor")[c] for c in model.components]
    n, state, out = len(model.sports), model.initial_state(), []
    for day in result.days:
        steady = model.chronic.steady_fatigue(state[:n])
        state = model.step(state, day.date, by_id[day.workout_id]).next_state
        out.append(max(x / max(s, f) for x, s, f in zip(state[n:], steady, floors)))
    return out


def ratio_summary(ratios: list[float], config) -> dict:
    """The largest daily ratio, the days at the cap (ratio >= AT_CAP_FRACTION x acwr_max) and the days above
    acwr_soft, with the limits they were counted against."""
    acwr_max, acwr_soft = float(config.value("acwr_max")), float(config.value("acwr_soft"))
    return {"largest_ratio": max(ratios, default=None),
            "days_at_cap": sum(1 for r in ratios if r >= AT_CAP_FRACTION * acwr_max),
            "days_above_soft": sum(1 for r in ratios if r > acwr_soft),
            "acwr_max": acwr_max, "acwr_soft": acwr_soft, "at_cap_fraction": AT_CAP_FRACTION}


def case_metrics(params: dict) -> dict:
    """Plan one regression case and reduce it to the report's numbers (a worker job)."""
    from optimiser.config.loader import load_config

    from benchmarks.problems import fixture_db

    config = load_config()
    with fixture_db(params.get("fixture_db")) as db:
        t0 = time.perf_counter()
        result, problem, model = plan_case(CASES[params["case"]], db, config, params["eps_scale"])
        runtime = time.perf_counter() - t0
    return {"runtime_s": runtime, "case": params["case"], "eps_scale": params["eps_scale"],
            "predicted_finish_seconds": result.predicted_finish_seconds, "qualified": result.qualified,
            "total_hours": sum(d.duration_min for d in result.days) / 60,
            "days": len(result.days)} | ratio_summary(max_ratios(problem, model, result, config), config)


def plans_at_cap(rows: list[dict]) -> int:
    """How many finished plans have at least one day at the cap."""
    return sum(1 for x in rows if x["ok"] and x["days_at_cap"] > 0)


def run(quick: bool, timeout_s: float, fixture_db: str | None = None) -> dict:
    from optimiser.config.loader import load_config

    config = load_config()
    names = QUICK_CASES if quick else tuple(CASES)
    rows = []
    for name in names:
        params = {"case": name, "eps_scale": EPS_SCALE} | ({"fixture_db": fixture_db} if fixture_db else {})
        m = measure("load_rules_case", params, timeout_s)
        rows.append(m.result | {"ok": True, "note": "", "runtime_s": m.runtime_s} if m.ok else
                    {"case": name, "ok": False, "note": m.note})
    return {"eps_scale": EPS_SCALE, "cases": list(CASES), "planned": list(names),
            "acwr_max": float(config.value("acwr_max")), "acwr_soft": float(config.value("acwr_soft")),
            "at_cap_fraction": AT_CAP_FRACTION, "rows": rows}
