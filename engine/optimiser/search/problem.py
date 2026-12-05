import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Literal, NamedTuple

from optimiser.model.interface import AthleteModel, WorkoutLike


Keep = Literal["cheapest", "fittest"]     # which label an ε box keeps: the cheapest, or the one with the lowest prune score


class NoFeasibleSchedule(Exception):
    """No schedule satisfies the plan rules (spec §7.2); the message names the rule that ended the search.

    `rule` is the rule that emptied the layer (`rule_text`'s names), or None when the search does not
    name one (brute force). `first_week` is True when that layer is in the block's first calendar week,
    where the one-session rule refuses every mode alike (`empty_layer_message`). `state_free` is True when
    the refusal does not depend on the partial plans' states, so no mode and no eps can change it and
    `make_plan` does not retry; by default it follows from the rule (`layer_is_state_free`), and
    `check_state_free_rules` sets it. All three are instance attributes, so they survive pickling."""

    def __init__(self, message: str, rule: str | None = None, first_week: bool = False,
                 state_free: bool | None = None) -> None:
        super().__init__(message)
        self.rule = rule
        self.first_week = first_week
        self.state_free = layer_is_state_free(rule, first_week) if state_free is None else state_free


@dataclass(frozen=True)
class WeekRules:
    """The calendar rules of spec §7.2.1, every value precomputed by the caller.

    `min_week_units` maps the Monday of a calendar week to the least total, in 15-min units, the week
    must reach when it closes (its Sunday, or the block's last day); a week with no entry has none.
    `week_cap_fraction` and `session_cap_minutes` hold one entry per slot: `None`, or the fraction of
    the chronic weekly minutes of the state before the step that the week's total may not exceed, or a
    session cap in minutes per sport (keyed by `workout.sport`; a sport with no key is not capped).
    `week_cap_floor_units` maps a Monday to a floor, in 15-min units, under that week's cap (absent: 0):
    the cap is `max(fraction × chronic, minimum, floor)` (`cap_floor_minutes`), so it is never below
    the week's minimum nor below one shortest session (decision TL-11). `pick_tolerance` is the
    relative tolerance of the final pick when no plan reaches the goal (§7.5).
    """
    min_week_units: Mapping[date, int]
    week_cap_fraction: tuple[float | None, ...]
    session_cap_minutes: tuple[Mapping[str, int] | None, ...]
    pick_tolerance: float
    week_cap_floor_units: Mapping[date, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("min_week_units", "week_cap_floor_units"):
            for monday, units in getattr(self, name).items():
                if not isinstance(monday, date) or monday.weekday() != 0:
                    raise ValueError(f"{name} must be keyed by Mondays, got {monday!r}")
                if isinstance(units, bool) or not isinstance(units, int) or units < 0:
                    raise ValueError(f"{name} must be non-negative integers, got {units!r} for {monday}")
        for f in self.week_cap_fraction:
            if f is not None and (isinstance(f, bool) or not isinstance(f, (int, float))
                                  or not math.isfinite(f) or f < 0):
                raise ValueError(f"week_cap_fraction entries must be None or finite and >= 0, got {f!r}")
        for caps in self.session_cap_minutes:
            for sport, cap in (caps or {}).items():
                if isinstance(cap, bool) or not isinstance(cap, int) or cap < 0:
                    raise ValueError(
                        f"session_cap_minutes must be non-negative integers, got {cap!r} for {sport!r}")
        t = self.pick_tolerance
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t < 0:
            raise ValueError(f"pick_tolerance must be finite and >= 0, got {t!r}")

    def cap_floor_minutes(self, monday: date) -> float:
        """The least the week cap of the week starting on `monday` can be, in minutes: the larger of the
        week's minimum and its cap floor. A constant of the problem, so the cap stays non-decreasing in
        fitness (spec §7.2.1, "Exactness")."""
        return 15.0 * max(self.min_week_units.get(monday, 0), self.week_cap_floor_units.get(monday, 0))


class TaperWeek(NamedTuple):
    monday: date
    slots: int              # the week's block days: its days in the block, before race day
    race_step: bool         # in the race step (cap 0.50); otherwise a step-down week (cap 0.80)


def taper_weeks(start_date: date, race_day: date, steps: int) -> tuple[TaperWeek, ...]:
    """The taper's calendar weeks, in date order (spec §7.2.1).

    The race step is the last calendar week with at least 4 block days and any later week (1–3 block
    days before a Tuesday to Thursday race); each of the `steps − 1` calendar weeks before it is a
    step-down week. If no week has 4 block days, every week of the block is in the race step.
    """
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
        raise ValueError(f"steps must be an integer of at least 1, got {steps!r}")
    if start_date >= race_day:
        return ()
    weeks: list[tuple[date, int]] = []          # (Monday, block days) of every week of the block
    monday = monday_of(start_date)
    while monday < race_day:
        days = sum(start_date <= monday + timedelta(days=i) < race_day for i in range(7))
        weeks.append((monday, days))
        monday += timedelta(days=7)
    last_long = max((i for i, (_, days) in enumerate(weeks) if days >= 4), default=0)
    first = max(0, last_long - (steps - 1))
    return tuple(TaperWeek(m, days, i >= last_long) for i, (m, days) in enumerate(weeks) if i >= first)


@dataclass(frozen=True)
class SearchProblem[S, W: WorkoutLike]:
    model: AthleteModel[S, W]
    workouts: tuple[W, ...]        # position = workout code in backpointers
    start_date: date               # slot d is start_date + d days
    num_days: int                  # D
    ceiling_minutes: int
    goal_seconds: float
    initial_state: S
    event: Any = None
    stratum: Any = None
    rules: WeekRules | None = None     # None: no week rules (spec §7.2.1)

    def __post_init__(self) -> None:
        if self.num_days < 1:
            raise ValueError(f"num_days must be at least 1, got {self.num_days}")
        if not self.workouts:
            raise ValueError("workouts must not be empty")
        if len(self.workouts) > 255:
            raise ValueError(f"workouts must have at most 255 entries, got {len(self.workouts)}")
        ids = [w.id for w in self.workouts]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate workout id in workouts")
        resting = [w.id for w in self.workouts if w.duration_min == 0]
        if len(resting) > 1:        # rest is the only 0-minute workout (empty_layer_message's premise 2)
            raise ValueError(f"workouts must have at most one 0-minute workout (rest), got {resting}")
        for w in self.workouts:
            if w.duration_min < 0 or w.duration_min % 15 != 0:
                raise ValueError(
                    f"duration_min must be a non-negative multiple of 15, "
                    f"got {w.duration_min} for workout {w.id!r}")
        if self.ceiling_minutes < 0:
            raise ValueError(f"ceiling_minutes must be non-negative, got {self.ceiling_minutes}")
        if self.rules is not None:
            for name in ("week_cap_fraction", "session_cap_minutes"):
                n = len(getattr(self.rules, name))
                if n != self.num_days:
                    raise ValueError(f"rules.{name} must have one entry per slot ({self.num_days}), got {n}")

    @property
    def ceiling_units(self) -> int:
        return self.ceiling_minutes // 15


@dataclass(frozen=True)
class SearchMeta:
    mode: str                      # "exact" | "eps" | "brute_force"
    eps: str | None                # repr(eps) in eps mode, else None
    layers: int                    # D
    max_labels: int                # largest layer after pruning (brute force: schedules evaluated)
    labels_per_layer: tuple[int, ...]   # empty for brute force
    runtime_s: float
    keep: str | None = None        # the keep rule in eps mode, else None
    runs: int = 1
    second_run_cut: bool = False


@dataclass(frozen=True)
class SearchResult:
    qualified: bool
    predicted_seconds: float
    total_cost: float
    schedule: tuple[str, ...]      # workout id per slot, length D
    meta: SearchMeta


def monday_of(day: date) -> date:
    """The Monday of the calendar week holding `day`."""
    return day - timedelta(days=day.weekday())


def weekly_minutes(problem: SearchProblem, schedule: Sequence[str]) -> list[tuple[date, int]]:
    """(Monday of the week, minutes used) for each calendar week touched by the block, in order."""
    minutes = {w.id: w.duration_min for w in problem.workouts}
    weeks: dict[date, int] = {}
    for d, wid in enumerate(schedule):
        day = problem.start_date + timedelta(days=d)
        monday = monday_of(day)
        weeks[monday] = weeks.get(monday, 0) + minutes[wid]
    return list(weeks.items())


def rule_text(problem: SearchProblem, rule: str, day: date, capped_week: bool = False) -> str:
    """The plan rule `rule` as an error message names it, for the week (or slot) of `day`."""
    week = monday_of(day).isoformat()
    if rule == "session_cap":
        return f"the late long-session cap on {day.isoformat()}"
    if rule == "ceiling":
        return f"the weekly ceiling of {problem.ceiling_units * 15} min in the week of {week}"
    if rule == "week_cap":
        return f"the taper cap for the week of {week}"
    if rule == "model":
        return f"the athlete model's feasibility rules on {day.isoformat()}"
    capped = " (the taper cap refused workouts that week)" if capped_week else ""
    if rule == "minimum":
        units = problem.rules.min_week_units.get(monday_of(day), 0) if problem.rules else 0
        return f"the weekly minimum of {units * 15} min for the week of {week}{capped}"
    if rule == "one_session":
        return f"the one-session-per-full-week rule for the week of {week}{capped}"
    raise ValueError(f"unknown rule {rule!r}")


# The rules whose refusals do not depend on the labels' states: when one of them empties a layer, every
# label of every mode is refused alike, so neither exact mode nor a finer eps can find a plan.
STATE_FREE_RULES = frozenset({"session_cap"})


def layer_is_state_free(rule: str | None, first_week: bool) -> bool:
    """Whether a layer the rule `rule` emptied would be empty in every mode and at every eps: a rule in
    `STATE_FREE_RULES`, or the one-session rule in the block's first week (`empty_layer_message`)."""
    return rule in STATE_FREE_RULES or (rule == "one_session" and first_week)


def _fitting_units(problem: SearchProblem) -> list[list[int]]:
    """Per slot, the durations in 15-min units of the workouts its session caps and the weekly ceiling
    allow, whatever the week's minutes so far (rest included)."""
    rules, ceiling = problem.rules, problem.ceiling_units
    out = []
    for d in range(problem.num_days):
        caps = rules.session_cap_minutes[d] if rules is not None else None
        out.append([w.duration_min // 15 for w in problem.workouts
                    if not (caps is not None and caps.get(w.sport) is not None and w.duration_min > caps[w.sport])
                    and w.duration_min // 15 <= ceiling])
    return out


def needed_week_units(problem: SearchProblem) -> tuple[int, ...]:
    """Per slot d, the least week counter a partial plan may have after day d's workout and still reach
    its week's minimum: the minimum less the most the week's later days can add, the longest workout
    each allows under its session caps and the ceiling (spec §7.2 step 6). On the day that closes the
    week it is the minimum itself.

    It depends only on the day and the week counter, never on the state, so a partial plan below it
    (which can never reach the minimum, whatever the model allows) shares its (day, week counter) with
    only such plans: dropping them early changes no other plan's pruning, in exact mode or in eps mode."""
    rules = problem.rules
    d_total = problem.num_days
    if rules is None or not rules.min_week_units:
        return (0,) * d_total
    most = [max(units, default=0) for units in _fitting_units(problem)]
    need = [0] * d_total
    later = 0                                   # the most the week's days after d can add
    for d in range(d_total - 1, -1, -1):
        day = problem.start_date + timedelta(days=d)
        if day.weekday() == 6 or d == d_total - 1:
            later = 0
        need[d] = max(0, rules.min_week_units.get(monday_of(day), 0) - later)
        later += most[d]
    return tuple(need)


def check_state_free_rules(problem: SearchProblem) -> None:
    """Raise `NoFeasibleSchedule` (`state_free` True) if a rule refuses every schedule whatever the states
    along it, before any search starts (spec §7.2, decision TL-16): a day on which no workout passes the
    session caps, or the ceiling on its own; a full week in which no day allows a session that is not
    rest (the one-session rule); a week whose minimum is above what its days can add at most. Only the
    session caps, the ceiling and the catalogue's durations are used, so every mode, every eps and the
    brute force refuse the same problems; the searches call it first, so `make_plan` does not retry.
    The first such rule in day order is named, as the search would reach it."""
    rules, d_total = problem.rules, problem.num_days
    fitting = _fitting_units(problem)
    week_most = 0                               # the most the week's days so far can add
    week_trains = False                         # some day of the week so far allows a non-rest session
    for d in range(d_total):
        day = problem.start_date + timedelta(days=d)
        if day.weekday() == 0:
            week_most, week_trains = 0, False
        rule = None
        if not fitting[d]:
            caps = rules.session_cap_minutes[d] if rules is not None else None
            capped_all = caps is not None and all(
                caps.get(w.sport) is not None and w.duration_min > caps[w.sport] for w in problem.workouts)
            rule = "session_cap" if capped_all else "ceiling"
        else:
            week_most += max(fitting[d])
            week_trains = week_trains or max(fitting[d]) > 0
            if day.weekday() == 6 or d == d_total - 1:
                minimum = rules.min_week_units.get(monday_of(day), 0) if rules is not None else 0
                if minimum > min(week_most, problem.ceiling_units):
                    rule = "minimum"
                elif day.weekday() == 6 and d >= 6 and not week_trains:
                    rule = "one_session"
        if rule is not None:
            hint = ("; the minimum comes from the recent weekly training and the weekly ceiling, so a lower "
                    "recent-training figure or a higher ceiling changes it" if rule == "minimum" else "")
            raise NoFeasibleSchedule(
                f"no schedule satisfies {rule_text(problem, rule, day)}: the session caps, the weekly ceiling and "
                f"the catalogue's durations rule it out whatever the training before it, so no eps or mode "
                f"changes it{hint}", rule, monday_of(day) <= problem.start_date, state_free=True)


def empty_layer_message(cause: str, day: date, eps_mode: bool, rule: str | None = None,
                        first_week: bool = False) -> str:
    """The `NoFeasibleSchedule` message of a layer the rule `rule` emptied; `cause` is its `rule_text`.

    A weekly minimum comes from the profile (spec §7.2.1), so its message says what changes it. In eps
    mode the message adds that eps merging may be the cause (it can discard the only partial plans able
    to meet a weekly rule, and `make_plan` retries at a finer eps), except where no mode can help: a rule
    whose refusals do not depend on the state, or the one-session rule in the block's first week
    (`first_week`: the week holds the block's first day). That rule empties a layer only when no partial
    plan trained that week, and in the first week every mode has the one partial plan that rests from
    the start, so exact mode and every eps refuse alike. The proof rests on two premises: (1) rest is
    feasible from every state (true of the physio model, which checks nothing for rest, and of the toy
    model, whose rest adds no load), so a partial plan that trained can rest to the week's end; (2) rest
    is the only 0-minute workout, so every partial plan with no minutes this week is the same all-rest
    path, kept by every mode and the parent of every first training day. `SearchProblem` enforces (2)."""
    hint = eps_mode and not layer_is_state_free(rule, first_week)
    if rule == "minimum":
        return (f"no schedule meets {cause} (the plan rules up to {day.isoformat()} left no partial plan); "
                f"the minimum comes from the recent weekly training and the weekly ceiling, so a lower "
                f"recent-training figure or a higher ceiling changes it"
                + ("; eps merging can also discard the only partial plans able to reach it, so exact mode "
                   "(or a finer eps) may find one" if hint else ""))
    if hint:
        return (f"eps mode found no schedule satisfying the plan rules up to {day.isoformat()}: "
                f"{cause} left no partial plan; eps merging can discard the only labels able to meet "
                f"the weekly rules, so exact mode (or a finer eps) may find one")
    if eps_mode and rule == "one_session" and first_week:
        return (f"eps mode found no schedule satisfying the plan rules up to {day.isoformat()}: "
                f"{cause} left no partial plan; in the block's first week every mode starts from the same "
                f"state, so no eps or mode changes it")
    if eps_mode:
        return (f"eps mode found no schedule satisfying the plan rules up to {day.isoformat()}: "
                f"{cause} left no partial plan; it does not depend on the state, so no eps or mode changes it")
    return f"no schedule satisfies the plan rules up to {day.isoformat()}: {cause} left no partial plan"
