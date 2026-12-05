"""From an athlete's profile to the finished plan (spec §5–§7)."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from types import MappingProxyType
from typing import Any, Literal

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
from optimiser.model.batch import BatchModel
from optimiser.search.dp import solve
from optimiser.search.two_runs import solve_eps_two_runs
from optimiser.search.problem import (
    NoFeasibleSchedule, SearchProblem, SearchResult, TaperWeek, WeekRules, monday_of,
    taper_weeks, weekly_minutes)

_REPLAY_REL_TOLERANCE = 1e-9   # floating-point agreement between search and replay, not a modelling value
_REPLAY_ABS_TOLERANCE = 1e-6
_ROUNDING = 1e-9               # floating-point slack when a minimum in minutes is rounded to 15-min units

Progress = Callable[[int, int], None]


def build_problem(inputs: PlanInputs, model: PhysioModelV1, config: Config) -> SearchProblem:
    profile = inputs.profile
    return SearchProblem(model=model, workouts=inputs.workouts, start_date=profile.block_start_date,
                         num_days=profile.num_days, ceiling_minutes=profile.ceiling_minutes,
                         goal_seconds=profile.goal_time_seconds, initial_state=model.initial_state(),
                         rules=week_rules(inputs, config, model))


@dataclass(frozen=True)
class _RuleParameters:
    consistency: float                  # consistency_min_fraction
    beginner_minutes: float             # beginner_floor_weekly_hours, in minutes
    steps: int                          # taper_steps[event type]
    race_step_cap: float                # taper_cap_fraction
    step_down_cap: float
    taper_min: float                    # taper_min_fraction
    late_days: int                      # late_session_days
    late_caps: Mapping[str, int]        # late_session_cap_minutes[event type]
    tolerance: float                    # pick_tolerance


def week_rules(inputs: PlanInputs, config: Config, model: PhysioModelV1) -> WeekRules:
    """The week rules of spec §7.2.1 for this athlete and block, from config, the profile and the
    model's starting state.

    The athlete's recent weekly minutes count only the event's sports. Every minimum is the smallest
    weekly total the week's days can make from the catalogue's durations (after the late session caps)
    at or above the computed value, never above the ceiling pro rata to the week's block days (if
    nothing reaches the value within it, the largest total that fits). A taper week whose only block day
    is race eve (`_race_eve_alone`: before a Tuesday race, or a 1-day block) has no minimum, for every
    athlete: race eve is never forced, though the search may still train there (decision TL-13); a
    block's 1-day first week that is not race eve (a Sunday start) keeps its minimum. Below the beginner
    floor there is no minimum outside the taper, and every other taper week asks for its cap floor, one
    shortest session (decision TL-15). The first weeks' minimums are then lowered to what the athlete
    can train from the starting state (`_within_reach_of_the_start`). The caps apply to every athlete.
    Every taper week's cap has a floor of the shortest non-rest session the catalogue offers on one of
    its days (after the late session caps), whatever the athlete's fitness, so a taper week always has
    room for one session (decision TL-11).
    """
    profile, event = inputs.profile, inputs.event_type
    p = _rule_parameters(config, event.name)
    start, days = profile.block_start_date, profile.num_days
    recent = 60.0 * sum(getattr(profile.recent_weekly_hours, s) for s in event.sports)

    fractions: list[float | None] = [None] * days
    targets: dict[date, tuple[float, int]] = {}          # Monday -> (minimum in minutes, block days)
    taper = taper_weeks(start, profile.race_date, p.steps)
    for week in taper:
        share = week.slots / 7
        for d in _slots_of(week.monday, start, days):
            fractions[d] = (p.race_step_cap if week.race_step else p.step_down_cap) * share
        if not _race_eve_alone(week, profile.race_date):       # race eve is never forced (TL-13)
            targets[week.monday] = (p.taper_min * recent * share, week.slots)
    tapered = {week.monday for week in taper}
    monday = monday_of(start)
    while monday < profile.race_date:
        if monday not in tapered and len(_slots_of(monday, start, days)) == 7:
            targets[monday] = (p.consistency * recent, 7)
        monday += timedelta(days=7)

    late = MappingProxyType(dict(p.late_caps))
    caps = tuple(late if d >= days - p.late_days else None for d in range(days))
    floors = {}                                         # Monday -> the taper week's cap floor, in units
    for week in taper:
        shortest = min((u for d in _slots_of(week.monday, start, days)
                        for u in _durations(inputs.workouts, caps[d]) if u > 0), default=0)
        if shortest > 0:
            floors[week.monday] = shortest
    if recent < p.beginner_minutes:                     # below the beginner floor: one session per taper week
        targets = {week.monday: (15.0 * floors[week.monday], week.slots) for week in taper
                   if not _race_eve_alone(week, profile.race_date) and week.monday in floors}
    minimums: dict[date, int] = {}
    for monday, (target, slots) in targets.items():
        units = _reachable_minimum(target, profile.ceiling_minutes * slots / 7,
                                   [_durations(inputs.workouts, caps[d]) for d in _slots_of(monday, start, days)])
        if units > 0:
            minimums[monday] = units
    if minimums:
        minimums = _within_reach_of_the_start(model, inputs.workouts, start, days, profile.ceiling_minutes // 15,
                                              caps, tapered, minimums)
    return WeekRules(min_week_units=minimums, week_cap_fraction=tuple(fractions),
                     session_cap_minutes=caps, pick_tolerance=p.tolerance, week_cap_floor_units=floors)


def _within_reach_of_the_start(model: PhysioModelV1, workouts: Sequence[Any], start: date, days: int,
                               ceiling_units: int, caps: Sequence[Mapping[str, int] | None],
                               tapered: set[date], minimums: dict[date, int]) -> dict[date, int]:
    """The minimums, each of the first weeks' lowered to a total the athlete can train from the starting state.

    An athlete whose recent training puts the starting fatigue near the model's caps may have to rest
    first and cannot reach a minimum set from their recent hours (decision TL-9). A forward pass from
    the initial state builds one feasible schedule, a week at a time: each day it steps every
    workout the day's session cap and the ceiling allow from the cheapest partial week of each total
    so far, keeping what the model finds feasible. Every total it reaches is the total of a real
    feasible schedule; a week whose minimum it cannot reach gets the largest total it did reach below
    it (in a taper week, where the week cap may refuse more, a total equal to the minimum). The pass
    continues from the cheapest partial week meeting the (possibly lowered) minimum, and stops after
    the first week with a minimum it met as it stood, so for most athletes it runs one week.

    Exactness is kept: the result depends only on the profile (through the initial state), the
    calendar and the catalogue, so it is one constant per problem, the same for every label, as the
    other lower limits are (design, "the principle that keeps the search exact").
    """
    out = dict(minimums)
    state = model.initial_state()
    monday = monday_of(start)
    while (monday - start).days < days:
        slots = _slots_of(monday, start, days)
        labels: dict[int, tuple[Any, float]] = {0: (state, 0.0)}      # weekly total in units -> (state, cost)
        for d in slots:
            day = start + timedelta(days=d)
            reached: dict[int, tuple[Any, float]] = {}
            for units, (s, cost) in labels.items():
                for w in workouts:
                    total = units + w.duration_min // 15
                    capped = caps[d] is not None and w.duration_min > caps[d].get(w.sport, w.duration_min)
                    if total > ceiling_units or capped:
                        continue
                    r = model.step(s, day, w)
                    if r.feasible and (total not in reached or cost + r.cost < reached[total][1]):
                        reached[total] = (r.next_state, cost + r.cost)
            labels = reached
        minimum = out.get(monday, 0)
        exact = monday in tapered
        meeting = [u for u in labels if (u == minimum if exact and minimum > 0 else u >= minimum)]
        if not meeting:
            minimum = max(u for u in labels if u <= minimum)          # rest is always feasible: 0 is reached
            if minimum > 0:
                out[monday] = minimum
            else:
                out.pop(monday, None)
            meeting = [minimum]
        state = min((labels[u] for u in meeting), key=lambda label: label[1])[0]
        if monday in minimums and out.get(monday) == minimums[monday]:
            break
        monday += timedelta(days=7)
    return out


def _race_eve_alone(week: TaperWeek, race_date: date) -> bool:
    """Whether the taper week's only block day is race eve (the day before race day): the Monday before a
    Tuesday race, or a 1-day block. Such a week never has a minimum (decisions TL-13 and TL-15)."""
    return week.slots == 1 and week.monday == monday_of(race_date - timedelta(days=1))


def _slots_of(monday: date, start: date, days: int) -> list[int]:
    """The slots (block days) of the calendar week starting on `monday`."""
    first = (monday - start).days
    return [d for d in range(first, first + 7) if 0 <= d < days]


def _durations(workouts: Sequence[Any], caps: Mapping[str, int] | None) -> set[int]:
    """The session lengths, in 15-min units, a day with these session caps allows (rest included)."""
    return {w.duration_min // 15 for w in workouts
            if caps is None or w.sport not in caps or w.duration_min <= caps[w.sport]}


def _reachable_minimum(target: float, cap: float, days: Sequence[set[int]]) -> int:
    """The smallest weekly total, in units, one session a day can make that reaches min(target, cap)
    without going above cap; the largest total within cap if none does."""
    totals = 1                                          # bit u set: a total of u units is reachable
    for lengths in days:
        totals = _union(totals, lengths)
    limit = math.floor(cap / 15 + _ROUNDING)
    needed = max(0, math.ceil(min(target, cap) / 15 - _ROUNDING))
    within = [u for u in range(limit + 1) if totals >> u & 1]
    return next((u for u in within if u >= needed), within[-1] if within else 0)


def _union(totals: int, lengths: set[int]) -> int:
    out = 0
    for u in lengths:
        out |= totals << u
    return out


def _rule_parameters(config: Config, event_type: str) -> _RuleParameters:
    def number(name: str, value: Any, what: str = "value") -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ConfigError(f"{name}: {what} must be a finite number of at least 0, got {value!r}")
        return float(value)

    def integer(name: str, value: Any, least: int, what: str = "value") -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < least:
            raise ConfigError(f"{name}: {what} must be an integer of at least {least}, got {value!r}")
        return value

    def for_event(name: str) -> Any:
        table = config.value(name)
        if not isinstance(table, dict) or event_type not in table:
            raise ConfigError(f"{name}: no entry for event type {event_type!r}")
        return table[event_type]

    cap_fraction = config.value("taper_cap_fraction")
    if not isinstance(cap_fraction, dict) or not {"race_step", "step_down"} <= set(cap_fraction):
        raise ConfigError(f"taper_cap_fraction: must give race_step and step_down, got {cap_fraction!r}")
    late_caps = for_event("late_session_cap_minutes")
    if not isinstance(late_caps, dict):
        raise ConfigError(f"late_session_cap_minutes: [{event_type}] must map sports to minutes, got {late_caps!r}")
    return _RuleParameters(
        consistency=number("consistency_min_fraction", config.value("consistency_min_fraction")),
        beginner_minutes=60.0 * number("beginner_floor_weekly_hours", config.value("beginner_floor_weekly_hours")),
        steps=integer("taper_steps", for_event("taper_steps"), 1, f"[{event_type}]"),
        race_step_cap=number("taper_cap_fraction", cap_fraction["race_step"], "race_step"),
        step_down_cap=number("taper_cap_fraction", cap_fraction["step_down"], "step_down"),
        taper_min=number("taper_min_fraction", config.value("taper_min_fraction")),
        late_days=integer("late_session_days", config.value("late_session_days"), 0),
        late_caps={sport: integer("late_session_cap_minutes", cap, 0, f"[{event_type}][{sport}]")
                   for sport, cap in late_caps.items()},
        tolerance=number("pick_tolerance", config.value("pick_tolerance")),
    )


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
              use_batch: bool = True, deadline: float | None = None) -> PlanResult:
    _check_options(mode, eps_scale)
    max_retries = _eps_retries(config)
    inputs = prepare_inputs(profile, session, config, catalogue)
    model = PhysioModelV1(inputs, config)
    problem = build_problem(inputs, model, config)
    if mode == "exact":
        result, scale, retries = solve(problem, "exact", None, progress), None, 0
    else:
        result, scale, retries = _solve_eps(problem, model, eps_scale, max_retries, progress, use_batch,
                                           deadline)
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
               progress: Progress | None, use_batch: bool = True,
               deadline: float | None = None) -> tuple[SearchResult, float, int]:
    """Search in eps mode, halving the scale after each NoFeasibleSchedule a finer eps might avoid (not one
    whose refusal does not depend on the state, `NoFeasibleSchedule.state_free`: the searches' check
    before the first day, `check_state_free_rules`, a rule in `STATE_FREE_RULES`, or the one-session rule
    in the block's first week, where every mode has only the partial plan that rests from the start).

    Each attempt is `solve_eps_two_runs`: today's search, then (if its plan misses the goal) the fittest
    search under `deadline`; it uses the batch search when the model supports it, and the reference
    search when the batch search refuses that attempt's eps as too fine for its group key (EpsTooFine).
    """
    retries = 0
    batch = use_batch and isinstance(model, BatchModel)
    while True:
        eps = model.default_eps(scale)
        try:
            return solve_eps_two_runs(problem, eps, progress, batch=batch, deadline=deadline), scale, retries
        except NoFeasibleSchedule as exc:
            if retries >= max_retries or exc.state_free:      # no finer eps can help
                raise
        retries += 1
        scale /= 2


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
                                  max_labels=result.meta.max_labels, runtime_s=result.meta.runtime_s,
                                  kept=result.meta.keep, runs=result.meta.runs,
                                  second_run_cut=result.meta.second_run_cut),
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
