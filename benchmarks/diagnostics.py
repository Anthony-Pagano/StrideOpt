"""Benchmark 5: what one plan for the reference athlete looks like — weekly hours, sport balance, taper, rest."""

from __future__ import annotations

import json
import time
from datetime import timedelta

from benchmarks.harness import measure

PROFILES_DIR = "cli/examples"
FULL = {"profile": "profile_703.json", "eps_scale": 1.0}
QUICK = {"profile": "profile_703_3weeks.json", "eps_scale": 2.0}
SPORTS = ("swim", "bike", "run")
BRICK_SPORTS = ("bike", "run")
# A reporting threshold, not a modelling value: the plan is said to taper when its final week's hours fall
# below this fraction of its peak week's (spec §9: a taper is "a model sanity check, not a guarantee").
TAPER_THRESHOLD = 0.6


def _sport_share(days) -> dict[str, float]:
    """Fraction of all training minutes per sport; a day's minutes split by its segments' time.

    A day whose segments have no timed duration goes to its own sport (a brick: evenly to bike and run)."""
    minutes = dict.fromkeys(SPORTS, 0.0)
    for day in days:
        seconds = {}
        for seg in day.segments_absolute:
            seconds[seg.sport] = seconds.get(seg.sport, 0) + seg.repeats * ((seg.duration_s or 0) + seg.recovery_s)
        total = sum(seconds.values())
        if total <= 0:
            if day.duration_min <= 0:
                continue
            seconds = dict.fromkeys(BRICK_SPORTS if day.sport == "brick" else (day.sport,), 1)
            total = len(seconds)
        for sport, s in seconds.items():
            minutes[sport] = minutes.get(sport, 0.0) + day.duration_min * s / total
    grand = sum(minutes.values())
    return {sport: (m / grand if grand > 0 else 0.0) for sport, m in minutes.items()}


def _longest_run(flags: list[bool]) -> int:
    best = current = 0
    for flag in flags:
        current = current + 1 if flag else 0
        best = max(best, current)
    return best


def plan_metrics(params: dict) -> dict:
    """Build one plan through make_plan and reduce it to the diagnostic metrics."""
    from sqlalchemy.orm import Session

    from optimiser.catalogue.schema import load_catalogue
    from optimiser.config.loader import load_config
    from optimiser.events.db import open_db
    from optimiser.model.physio_v1 import PhysioModelV1
    from optimiser.planning.plan import build_problem, make_plan
    from optimiser.profile.prepare import prepare_inputs
    from optimiser.profile.schema import Profile

    from benchmarks.harness import REPO_ROOT
    from benchmarks.load_rules import max_ratios, ratio_summary
    from benchmarks.problems import fixture_db

    profile = Profile.model_validate(json.loads((REPO_ROOT / PROFILES_DIR / params["profile"]).read_text()))
    config, catalogue = load_config(), load_catalogue()
    with fixture_db(params.get("fixture_db")) as db:
        engine = open_db(db, create=False)
        try:
            with Session(engine) as session:
                t0 = time.perf_counter()        # the whole of make_plan: inputs, search, retries, replay check
                plan = make_plan(profile, session, config, catalogue, mode="eps", eps_scale=params["eps_scale"])
                runtime = time.perf_counter() - t0
                inputs = prepare_inputs(profile, session, config, catalogue)    # for the ratio replay, untimed
        finally:
            engine.dispose()
    model = PhysioModelV1(inputs, config)
    ratios = ratio_summary(max_ratios(build_problem(inputs, model, config), model, plan, config), config)

    weeks = [(w.week_start, w.minutes_used / 60, w.ceiling_minutes / 60) for w in plan.weekly_summary]
    sessions: dict = {}
    block_days: dict = {}
    for day in plan.days:
        monday = (day.date - timedelta(days=day.date.weekday())).isoformat()
        sessions[monday] = sessions.get(monday, 0) + (day.workout_id != "rest")
        block_days[monday] = block_days.get(monday, 0) + 1
    hours = [h for _, h, _ in weeks]
    peak, final = max(hours), hours[-1]
    rest = [day.workout_id == "rest" for day in plan.days]
    return {
        "runtime_s": runtime,
        "profile": params["profile"],
        "days": len(plan.days),
        "eps_scale": plan.search_meta.eps_scale,
        "retries": plan.search_meta.retries,
        "predicted_finish_seconds": plan.predicted_finish_seconds,
        "goal_seconds": plan.goal_seconds,
        "baseline_finish_seconds": plan.baseline_finish_seconds,
        "qualified": plan.qualified,
        "total_fatigue_cost": plan.total_fatigue_cost,
        "max_labels": plan.search_meta.max_labels,
        "weekly_hours": [{"week_start": start.isoformat(), "hours": h, "ceiling_hours": c} for start, h, c in weeks],
        "sport_share": _sport_share(plan.days),
        "sessions_per_week": [{"week_start": monday, "sessions": n} for monday, n in sessions.items()],
        "taper": {"peak_week_hours": peak, "final_week_hours": final,
                  "final_week_fraction_of_peak": final / peak if peak > 0 else None,
                  "present": final < TAPER_THRESHOLD * peak, "threshold": TAPER_THRESHOLD,
                  "final_week_days": block_days[weeks[-1][0].isoformat()]},
        "longest_rest_run_days": _longest_run(rest),
        "days_without_rest_longest_run": _longest_run([not r for r in rest]),
        "acute_chronic": ratios,
        "ok": True,
    }


def run(quick: bool, timeout_s: float, fixture_db: str | None = None) -> dict:
    params = (QUICK if quick else FULL) | ({"fixture_db": fixture_db} if fixture_db is not None else {})
    m = measure("plan_diagnostics", params, timeout_s)
    if not m.ok:
        return {"ok": False, "note": m.note}
    return m.result | {"ok": True, "note": "", "runtime_s": m.runtime_s, "peak_rss_mb": m.peak_rss_mb}
