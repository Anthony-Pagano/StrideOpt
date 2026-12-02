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
# eps_reachable: goal = ε's own best reachable time at that scale + this margin, so both searches qualify.
EPS_REACHABLE_MARGIN_S = 5.0
GOAL_KINDS = ("far", "just_inside", "eps_reachable", "easy")
EPS_SCALES = {False: (0.25, 0.5, 1.0, 2.0), True: (1.0, 2.0)}
# Rounding allowed before ε counts as beating brute force (floating-point agreement, not a modelling value).
TIME_TOL_S = 1e-6
COST_REL_TOL = 1e-9

_EPS_FIELDS = ("eps", "time_lost_s", "false_not_qualified", "cost_ratio", "eps_runtime_s", "truth_violated")


def _outcome(res) -> dict:
    return {"qualified": res.qualified, "predicted_seconds": res.predicted_seconds,
            "total_cost": res.total_cost, "sessions": sum(1 for wid in res.schedule if wid != "rest")}


def truth_violation(bf: dict, eps: dict) -> str | None:
    """Why ε beats brute force on the objective (spec §2) beyond rounding, or None when it does not."""
    if not bf["qualified"] and eps["predicted_seconds"] < bf["predicted_seconds"] - TIME_TOL_S:
        return "ε time below brute force's although nothing qualifies"
    if bf["qualified"] and eps["qualified"] and \
            eps["total_cost"] < bf["total_cost"] - COST_REL_TOL * abs(bf["total_cost"]):
        return "ε cost below brute force's although both qualify"
    return None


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
        out = fn(*args)
        elapsed = time.perf_counter() - t0
        searching += elapsed
        return out, elapsed

    def at(goal_s: float):
        return dataclasses.replace(problem, goal_seconds=goal_s)

    best, best_s = timed(brute_force, at(0.0))                  # nothing qualifies at goal 0: the best time
    t_star = best.predicted_seconds
    if goal != "eps_reachable":
        goal_s = t_star + GOAL_OFFSETS_S[goal]
        truth, truth_s = (best, best_s) if goal == "far" else timed(brute_force, at(goal_s))   # far: same answer
    rows = []
    for scale in params["eps_scales"]:
        eps_value = model.default_eps(scale)
        row = {"athlete": athlete, "goal": goal, "goal_seconds": None, "t_star_seconds": t_star,
               "eps_scale": scale, "brute_force": None, "brute_force_runtime_s": None}
        try:
            if goal == "eps_reachable":                         # pruning ignores the goal: ε's far answer
                reach, _ = timed(solve_batch, at(0.0), eps_value)   # is its best reachable time
                goal_s = reach.predicted_seconds + EPS_REACHABLE_MARGIN_S
                truth, truth_s = timed(brute_force, at(goal_s))
            row |= {"goal_seconds": goal_s, "brute_force": _outcome(truth), "brute_force_runtime_s": truth_s}
            res, res_s = timed(solve_batch, at(goal_s), eps_value)
        except NoFeasibleSchedule as exc:
            rows.append(row | dict.fromkeys(_EPS_FIELDS) | {"ok": False, "note": f"ε found no schedule: {exc}"})
            continue
        bf, eps = row["brute_force"], _outcome(res)
        both = bf["qualified"] and eps["qualified"] and bf["total_cost"] > 0
        violation = truth_violation(bf, eps)
        rows.append(row | {"eps": eps, "time_lost_s": eps["predicted_seconds"] - bf["predicted_seconds"],
                           "false_not_qualified": bf["qualified"] and not eps["qualified"],
                           "cost_ratio": eps["total_cost"] / bf["total_cost"] if both else None,
                           "eps_runtime_s": res_s, "truth_violated": violation is not None,
                           "ok": True, "note": violation or ""})
    return {"runtime_s": searching, "rows": rows}


def _range(values: list[float]) -> dict | None:
    return {"min": min(values), "max": max(values)} if values else None


def _ratios(rows: list[dict]) -> dict:
    values = [r["cost_ratio"] for r in rows if r["cost_ratio"] is not None]
    return {"min": min(values) if values else None, "max": max(values) if values else None, "n": len(values)}


def _summary(rows: list[dict], scales: tuple[float, ...]) -> dict:
    out = {}
    for scale in scales:
        mine = [r for r in rows if r["eps_scale"] == scale]
        done = [r for r in mine if r["ok"]]
        inside = [r for r in done if r["goal"] == "just_inside"]
        far = _range([r["time_lost_s"] for r in done if r["goal"] == "far"])
        out[f"{scale:g}"] = {
            "far_time_lost_s": far,
            # ε at this scale met no goal tighter than t* plus this many seconds on these cases
            "tightest_goal_margin_s": far["max"] if far else None,
            "just_inside_false_not_qualified": {"count": sum(r["false_not_qualified"] for r in inside),
                                                "of": len(inside)},
            "cost_ratio": {kind: _ratios([r for r in done if r["goal"] == kind])
                           for kind in ("just_inside", "eps_reachable", "easy")},
            "truth_violations": sum(1 for r in mine if r["truth_violated"]),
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
        for goal in GOAL_KINDS:
            params = {"athlete": athlete, "goal": goal, "days": days, "workout_ids": workout_ids,
                      "eps_scales": list(scales),
                      "profile_changes": {"block_start_date": BLOCK_START, "race_date": race} | changes}
            m = measure("eps_gap_case", params, timeout_s)
            if m.ok:
                rows.extend(m.result["rows"])
                continue
            for scale in scales:
                rows.append({"athlete": athlete, "goal": goal, "goal_seconds": None, "t_star_seconds": None,
                             "eps_scale": scale, "brute_force": None, "brute_force_runtime_s": None}
                            | dict.fromkeys(_EPS_FIELDS) | {"ok": False, "note": m.note})
    instance = {
        "block_start_date": BLOCK_START, "race_date": race, "days": days, "workout_ids": workout_ids,
        "athletes": ATHLETES, "eps_scales": list(scales),
        "goals": {**{kind: {"base": "t_star", "offset_s": off} for kind, off in GOAL_OFFSETS_S.items()},
                  "eps_reachable": {"base": "eps_best_time_at_scale", "offset_s": EPS_REACHABLE_MARGIN_S}},
    }
    return {"instance": instance, "rows": rows, "summary": _summary(rows, scales)}
