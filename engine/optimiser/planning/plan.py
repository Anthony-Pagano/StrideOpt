"""From an athlete's profile to the finished plan (spec §5–§7)."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Sequence
from datetime import timedelta
from typing import Literal

from sqlalchemy.orm import Session

from optimiser.catalogue.schema import Catalogue
from optimiser.config.loader import Config, ConfigError
from optimiser.events.db import SYNTHETIC_SOURCE, EventDistributions, count_races_with_results
from optimiser.model.physio_v1 import PhysioModelV1, PhysioState
from optimiser.planning.result import (
    FieldUsed, PlanDay, PlanResult, ProvenanceEntry, SearchSummary, SegmentTarget, WeekSummary)
from optimiser.profile.prepare import PlanInputs, prepare_inputs
from optimiser.profile.schema import Profile
from optimiser.profile.targets import absolute_segments
from optimiser.model.batch import BatchModel, EpsTooFine
from optimiser.search.batch import solve_batch
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule, SearchProblem, SearchResult, weekly_minutes

_REPLAY_REL_TOLERANCE = 1e-9   # floating-point agreement between search and replay, not a modelling value
_REPLAY_ABS_TOLERANCE = 1e-6

Progress = Callable[[int, int], None]


def build_problem(inputs: PlanInputs, model: PhysioModelV1) -> SearchProblem:
    profile = inputs.profile
    return SearchProblem(model=model, workouts=inputs.workouts, start_date=profile.block_start_date,
                         num_days=profile.num_days, ceiling_minutes=profile.ceiling_minutes,
                         goal_seconds=profile.goal_time_seconds, initial_state=model.initial_state())


def replay(model: PhysioModelV1, problem: SearchProblem,
           schedule: Sequence[str]) -> tuple[PhysioState, float]:
    """Step the schedule through the model; (state after the final overnight, total cost)."""
    by_id = {w.id: w for w in problem.workouts}
    state, cost = problem.initial_state, 0.0
    for d, wid in enumerate(schedule):
        day = problem.start_date + timedelta(days=d)
        workout = by_id.get(wid)
        if workout is None:
            raise ValueError(f"day {d} ({day.isoformat()}): unknown workout {wid!r}")
        result = model.step(state, day, workout)
        if not result.feasible:
            raise ValueError(f"day {d} ({day.isoformat()}): workout {wid!r} is infeasible")
        state, cost = result.next_state, cost + result.cost
    return model.overnight(state), cost


def make_plan(profile: Profile, session: Session, config: Config, catalogue: Catalogue, *,
              mode: Literal["eps", "exact"] = "eps", eps_scale: float = 1.0,
              progress: Callable[[int, int], None] | None = None,
              use_batch: bool = True) -> PlanResult:
    _check_options(mode, eps_scale)
    max_retries = _eps_retries(config)
    inputs = prepare_inputs(profile, session, config, catalogue)
    model = PhysioModelV1(inputs, config)
    problem = build_problem(inputs, model)
    if mode == "exact":
        result, scale, retries = solve(problem, "exact", None, progress), None, 0
    else:
        result, scale, retries = _solve_eps(problem, model, eps_scale, max_retries, progress, use_batch)
    final_state = _checked_replay(model, problem, result)
    field = field_used(session, inputs.distributions)
    return _assemble(inputs, model, problem, result, final_state, config, catalogue, scale, retries,
                     field)


def field_used(session: Session, dists: EventDistributions) -> FieldUsed:
    """The field the distributions come from: the type's pooled curve, or the race's own."""
    return FieldUsed(
        source=dists.source,
        synthetic=SYNTHETIC_SOURCE in dists.source.split("; "),
        pooled=dists.pooled,
        races=count_races_with_results(session, dists.event_type.name) if dists.pooled else 1,
        years=dists.years,
    )


def _check_options(mode: str, eps_scale: float) -> None:
    if mode not in ("eps", "exact"):
        raise ValueError(f"mode must be 'eps' or 'exact', got {mode!r}")
    if (isinstance(eps_scale, bool) or not isinstance(eps_scale, (int, float))
            or not math.isfinite(eps_scale) or eps_scale <= 0):
        raise ValueError(f"eps_scale must be a finite number greater than 0, got {eps_scale!r}")


def _eps_retries(config: Config) -> int:
    value = config.value("search_eps_retries")
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(f"search_eps_retries must be a non-negative integer, got {value!r}")
    return value


def _solve_eps(problem: SearchProblem, model: PhysioModelV1, scale: float, max_retries: int,
               progress: Progress | None, use_batch: bool = True) -> tuple[SearchResult, float, int]:
    """Search in eps mode, halving the scale after each NoFeasibleSchedule.

    Each attempt uses the batch search when the model supports it, and the reference search when the
    batch search refuses that attempt's eps as too fine for its group key (EpsTooFine).
    """
    retries = 0
    batch = use_batch and isinstance(model, BatchModel)
    while True:
        eps = model.default_eps(scale)
        try:
            return _solve_eps_once(problem, eps, progress, batch), scale, retries
        except NoFeasibleSchedule:
            if retries >= max_retries:
                raise
        retries += 1
        scale /= 2


def _solve_eps_once(problem: SearchProblem, eps: object, progress: Progress | None,
                    batch: bool) -> SearchResult:
    if batch:
        try:
            return solve_batch(problem, eps, progress)
        except EpsTooFine:
            pass                    # the reference search keys boxes by tuple and has no such limit
    return solve(problem, "eps", eps, progress)


def _checked_replay(model: PhysioModelV1, problem: SearchProblem, result: SearchResult) -> PhysioState:
    state, cost = replay(model, problem, result.schedule)
    seconds = model.race_performance(state)
    close = {"rel_tol": _REPLAY_REL_TOLERANCE, "abs_tol": _REPLAY_ABS_TOLERANCE}
    if not (math.isclose(cost, result.total_cost, **close)
            and math.isclose(seconds, result.predicted_seconds, **close)):
        raise RuntimeError(
            f"replay disagrees with the search: replay (cost, seconds) = ({cost!r}, {seconds!r}), "
            f"search = ({result.total_cost!r}, {result.predicted_seconds!r})")
    return state


def _assemble(inputs: PlanInputs, model: PhysioModelV1, problem: SearchProblem, result: SearchResult,
              final_state: PhysioState, config: Config, catalogue: Catalogue,
              scale: float | None, retries: int, field: FieldUsed) -> PlanResult:
    goal = problem.goal_seconds
    return PlanResult(
        qualified=result.qualified,
        predicted_finish_seconds=result.predicted_seconds,
        goal_seconds=goal,
        miss_seconds=None if result.qualified else result.predicted_seconds - goal,
        baseline_finish_seconds=inputs.baseline_finish_seconds,
        predicted_splits=model.race_splits(final_state),
        total_fatigue_cost=result.total_cost,
        days=_days(inputs, problem, result.schedule),
        weekly_summary=tuple(WeekSummary(week_start=monday, minutes_used=minutes,
                                         ceiling_minutes=problem.ceiling_minutes)
                             for monday, minutes in weekly_minutes(problem, result.schedule)),
        model_provenance=_provenance(config, catalogue),
        search_meta=SearchSummary(mode=result.meta.mode, eps=result.meta.eps, eps_scale=scale,
                                  retries=retries, layers=result.meta.layers,
                                  max_labels=result.meta.max_labels, runtime_s=result.meta.runtime_s),
        field=field,
    )


def _days(inputs: PlanInputs, problem: SearchProblem, schedule: Sequence[str]) -> tuple[PlanDay, ...]:
    by_id = {w.id: w for w in problem.workouts}
    anchors = inputs.baseline.anchors
    days = []
    for d, wid in enumerate(schedule):
        w = by_id[wid]
        segments = tuple(SegmentTarget(sport=s.sport, duration_s=s.duration_s, distance_m=s.distance_m,
                                       repeats=s.repeats, recovery_s=s.recovery_s, target=s.target)
                         for s in absolute_segments(w, anchors))
        days.append(PlanDay(date=problem.start_date + timedelta(days=d), workout_id=w.id, name=w.name,
                            sport=w.sport, duration_min=w.total_duration_min, segments_absolute=segments))
    return tuple(days)


def _provenance(config: Config, catalogue: Catalogue) -> tuple[ProvenanceEntry, ...]:
    entries = [ProvenanceEntry(parameter=p.name, value=copy.deepcopy(p.value),     # never alias the Config
                               status=p.status, source=p.source)
               for p in config.provenance()]
    entries.append(ProvenanceEntry(parameter="catalogue", value=catalogue.version,
                                   status=catalogue.provenance.status, source=catalogue.provenance.source))
    return tuple(entries)
