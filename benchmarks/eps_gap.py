"""Benchmark 4: how far ε-mode falls short of the true optimum (decision M3-16), with brute force as the truth."""

from __future__ import annotations

import dataclasses
import time
from datetime import date

from benchmarks.harness import measure

# The fixed instances. An 8-day block from Monday to Monday holds one full Monday–Sunday week, so the
# one-session-per-full-week rule applies; the quick block runs Monday to Friday.
BLOCK_START = "2027-04-05"
RACE_DATE = {False: "2027-04-13", True: "2027-04-10"}
WORKOUT_IDS = ("rest", "bike_endurance_60", "run_tempo_45", "swim_endurance_45", "bike_threshold_60")
QUICK_WORKOUTS = 4
ATHLETES = {
    "trained": {},
    "untrained": {"recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0}},
    "heavy": {"recent_weekly_hours": {"swim": 3, "bike": 8, "run": 5}},
}
# Goal = brute-force best time t* + offset: far (nothing qualifies), just inside (the best plans qualify), easy.
GOAL_OFFSETS_S = {"far": -600.0, "just_inside": 20.0, "easy": 600.0}
EPS_SCALES = {False: (0.25, 0.5, 1.0, 2.0), True: (1.0, 2.0)}

_EPS_FIELDS = ("eps", "time_lost_s", "false_not_qualified", "cost_ratio")


def _outcome(res) -> dict:
    return {"qualified": res.qualified, "predicted_seconds": res.predicted_seconds,
            "total_cost": res.total_cost, "sessions": sum(1 for wid in res.schedule if wid != "rest")}


def run_case(params: dict) -> dict:
    """One athlete × goal kind: brute force for the truth, then batch ε at each scale; one row per scale."""
    from optimiser.search.batch import solve_batch
    from optimiser.search.brute_force import brute_force
    from optimiser.search.problem import NoFeasibleSchedule

    from benchmarks.problems import physio_problem

    athlete, goal = params["athlete"], params["goal"]
    problem, model = physio_problem(params["days"], profile_changes=params["profile_changes"],
                                    workout_ids=params["workout_ids"])
    searching = 0.0

    def timed(fn, *args):
        nonlocal searching
        t0 = time.perf_counter()
        try:
            return fn(*args)
        finally:
            searching += time.perf_counter() - t0

    best = timed(brute_force, dataclasses.replace(problem, goal_seconds=0.0))   # nothing qualifies: best time
    problem = dataclasses.replace(problem, goal_seconds=best.predicted_seconds + GOAL_OFFSETS_S[goal])
    truth = best if goal == "far" else timed(brute_force, problem)              # far: the same answer
    bf = _outcome(truth)
    rows = []
    for scale in params["eps_scales"]:
        row = {"athlete": athlete, "goal": goal, "goal_seconds": problem.goal_seconds, "eps_scale": scale,
               "brute_force": bf}
        try:
            res = timed(solve_batch, problem, model.default_eps(scale))
        except NoFeasibleSchedule as exc:
            rows.append(row | dict.fromkeys(_EPS_FIELDS) | {"ok": False, "note": f"ε found no schedule: {exc}"})
            continue
        eps = _outcome(res)
        both = bf["qualified"] and eps["qualified"] and bf["total_cost"] > 0
        rows.append(row | {"eps": eps, "time_lost_s": eps["predicted_seconds"] - bf["predicted_seconds"],
                           "false_not_qualified": bf["qualified"] and not eps["qualified"],
                           "cost_ratio": eps["total_cost"] / bf["total_cost"] if both else None,
                           "ok": True, "note": ""})
    return {"runtime_s": searching, "rows": rows}


def _range(values: list[float]) -> dict | None:
    return {"min": min(values), "max": max(values)} if values else None


def _summary(rows: list[dict], scales: tuple[float, ...]) -> dict:
    out = {}
    for scale in scales:
        done = [r for r in rows if r["eps_scale"] == scale and r["ok"]]
        inside = [r for r in done if r["goal"] == "just_inside"]
        out[f"{scale:g}"] = {
            "far_time_lost_s": _range([r["time_lost_s"] for r in done if r["goal"] == "far"]),
            "just_inside_false_not_qualified": {"count": sum(r["false_not_qualified"] for r in inside),
                                                "of": len(inside)},
            "cost_ratio": _range([r["cost_ratio"] for r in done if r["cost_ratio"] is not None]),
        }
    return out


def run(quick: bool, timeout_s: float) -> dict:
    """Every athlete × goal kind as one measured job; rows flattened, with a per-scale summary."""
    race = RACE_DATE[quick]
    workout_ids = list(WORKOUT_IDS[:QUICK_WORKOUTS] if quick else WORKOUT_IDS)
    scales = EPS_SCALES[quick]
    days = (date.fromisoformat(race) - date.fromisoformat(BLOCK_START)).days
    rows = []
    for athlete, changes in ATHLETES.items():
        for goal in GOAL_OFFSETS_S:
            params = {"athlete": athlete, "goal": goal, "days": days, "workout_ids": workout_ids,
                      "eps_scales": list(scales),
                      "profile_changes": {"block_start_date": BLOCK_START, "race_date": race} | changes}
            m = measure("eps_gap_case", params, timeout_s)
            if m.ok:
                rows.extend(m.result["rows"])
                continue
            for scale in scales:
                rows.append({"athlete": athlete, "goal": goal, "goal_seconds": None, "eps_scale": scale,
                             "brute_force": None} | dict.fromkeys(_EPS_FIELDS) | {"ok": False, "note": m.note})
    return {"rows": rows, "summary": _summary(rows, scales)}
