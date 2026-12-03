"""PhysioModelV1: per-sport fitness and per-component fatigue (spec §6.3; design in the M3 plan).

State: fitness per sport in scope (event-type order), then fatigue per component in scope.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from collections.abc import Sequence
from typing import Any, NamedTuple

import numpy as np

from optimiser.catalogue.schema import Workout
from optimiser.model.interface import StepResult
from optimiser.config.loader import Config, ConfigError
from optimiser.model.readiness import Readiness, compute_readiness
from optimiser.model.response import GainCurve, gain_curve
from optimiser.profile.prepare import PlanInputs
from optimiser.model.batch import EpsTooFine

PhysioState = tuple[float, ...]

_DAYS_PER_WEEK = 7

_MAX_BOX_COUNT = 2**62      # every box index, and every intermediate of its mixed-radix sum, fits in int64


@dataclass(frozen=True)
class PhysioEps:
    fitness: tuple[tuple[float, float, float], ...]     # per sport: (z_lo, z_hi, width)
    fatigue: tuple[tuple[float, int], ...]              # per component: (width, boxes)


class _WorkoutTable(NamedTuple):
    own: tuple[float, ...]     # own_s(w): the workout's stimulus per sport in scope
    eff: tuple[float, ...]     # eff_s(w): Σ_t transfer[t][s] · stim_t(w), per sport in scope
    load: tuple[float, ...]    # load_c(w): fatigue load per component in scope


class PhysioModelV1:
    def __init__(self, inputs: PlanInputs, config: Config) -> None:
        self.sports: tuple[str, ...] = tuple(inputs.event_type.sports)
        self.components: tuple[str, ...] = ("overall", "legs") + (("upper",) if "swim" in self.sports else ())
        self._validate_parameters(config)
        self._read_parameters(config)
        self._workouts = {w.id: self._workout_table(w) for w in inputs.workouts}
        self._check_contract()
        # from the model's own config, so the floor, the initial state and the carry-over agree with each other
        self.readiness: Readiness = compute_readiness(inputs.event_type, inputs.profile.recent_weekly_hours, config)
        self._set_initial_state(inputs)
        self._set_race_and_boxes(inputs)

    # ---- construction helpers -------------------------------------------------------------

    def _validate_parameters(self, config: Config) -> None:
        """Refuse parameter values under which the model could not meet the search's contract (P2, P3).

        Only the sports and components in scope are checked. Runs before any value is used, so a bad
        value is a ConfigError and never a ZeroDivisionError or a math domain error.
        """
        sports, comps = self.sports, self.components

        def number(name: str, value: Any, what: str) -> float:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ConfigError(f"{name}: {what} must be a finite number, got {value!r}")
            return float(value)

        def check(name: str, value: Any, what: str, ok: Any, rule: str) -> None:
            if not ok(number(name, value, what)):
                raise ConfigError(f"{name}: {what} must be {rule}, got {value!r}")

        positive, non_negative = (lambda v: v > 0.0), (lambda v: v >= 0.0)
        for name, keys in (("fitness_tau_days", sports), ("fatigue_tau_days", comps),
                           ("fatigue_cap", comps), ("eps_fitness_minutes", sports)):
            table = config.value(name)
            for k in keys:
                check(name, table[k], f"[{k}]", positive, "greater than 0")
        for name, keys in (("fitness_tau_days", sports), ("fatigue_tau_days", comps)):
            table = config.value(name)
            for k in keys:                      # the daily decay exp(-1/tau) must stay below 1 in floating point
                check(name, table[k], f"[{k}]", lambda v: math.exp(-1.0 / v) < 1.0,
                      "small enough that its daily decay is below 1")
        transfer = config.value("transfer")
        for t in sports:
            for s in sports:
                check("transfer", transfer[t][s], f"[{t}][{s}]", non_negative, "at least 0")
        check("fatigue_fitness_relief", config.value("fatigue_fitness_relief"), "value", non_negative, "at least 0")
        tolerance = config.value("session_tolerance")
        for field in ("base", "per_fitness_z"):
            for s in sports:
                check("session_tolerance", tolerance[field][s], f"{field}[{s}]", non_negative, "at least 0")
        cost = config.value("fatigue_cost")
        for c in comps:
            check("fatigue_cost", cost["weight"][c], f"weight[{c}]", non_negative, "at least 0")
        check("fatigue_cost", cost["exponent"], "exponent", positive, "greater than 0")
        penalty = config.value("race_fatigue_penalty_z")
        for s in sports:
            for c in comps:
                check("race_fatigue_penalty_z", penalty[s][c], f"[{s}][{c}]", non_negative, "at least 0")
        recent = config.value("recent_training")
        check("recent_training", recent["stimulus_per_hour"], "stimulus_per_hour", non_negative, "at least 0")
        for field in ("leg_factor", "upper_factor"):
            for s in sports:
                check("recent_training", recent[field][s], f"{field}[{s}]", non_negative, "at least 0")
        boxes = config.value("eps_fatigue_boxes")
        for c in comps:
            check("eps_fatigue_boxes", boxes[c], f"[{c}]", lambda v: v >= 1.0 and v == int(v),
                  "a whole number, at least 1")
        box_range = config.value("fitness_box_range_pct")
        check("fitness_box_range_pct", box_range["slower"], "slower", non_negative, "at least 0")
        check("fitness_box_range_pct", box_range["faster"], "faster", lambda v: 0.0 <= v < 100.0,
              "at least 0 and below 100")

    def _read_parameters(self, config: Config) -> None:
        """Read every model parameter once, into plain floats and tuples ordered by sport/component."""
        sports, comps = self.sports, self.components
        fitness_tau = config.value("fitness_tau_days")
        fatigue_tau = config.value("fatigue_tau_days")
        returns = config.value("diminishing_returns")
        transfer = config.value("transfer")
        cap = config.value("fatigue_cap")
        tolerance = config.value("session_tolerance")
        cost = config.value("fatigue_cost")
        penalty = config.value("race_fatigue_penalty_z")
        recent = config.value("recent_training")
        eps_fitness = config.value("eps_fitness_minutes")
        eps_fatigue = config.value("eps_fatigue_boxes")
        box_range = config.value("fitness_box_range_pct")

        self._fitness_decay = tuple(math.exp(-1.0 / float(fitness_tau[s])) for s in sports)    # λ_s
        self._fatigue_decay = tuple(math.exp(-1.0 / float(fatigue_tau[c])) for c in comps)     # μ_c
        self._curves: tuple[GainCurve, ...] = tuple(gain_curve(returns, s) for s in sports)
        self._transfer = tuple(tuple(float(transfer[t][s]) for s in sports) for t in sports)  # [t][s]
        self._relief = float(config.value("fatigue_fitness_relief"))
        self._fatigue_cap = tuple(float(cap[c]) for c in comps)
        self._tolerance_base = tuple(float(tolerance["base"][s]) for s in sports)
        self._tolerance_per_z = tuple(float(tolerance["per_fitness_z"][s]) for s in sports)
        self._cost_weight = tuple(float(cost["weight"][c]) for c in comps)
        self._cost_exponent = float(cost["exponent"])
        self._race_penalty = tuple(tuple(float(penalty[s][c]) for c in comps) for s in sports)
        self._recent_stimulus_per_hour = float(recent["stimulus_per_hour"])
        self._recent_factor = {
            "overall": tuple(1.0 for _ in sports),
            "legs": tuple(float(recent["leg_factor"][s]) for s in sports),
            "upper": tuple(float(recent["upper_factor"][s]) for s in sports),
        }
        self._eps_fitness_minutes = tuple(float(eps_fitness[s]) for s in sports)
        self._eps_fatigue_boxes = tuple(float(eps_fatigue[c]) for c in comps)
        self._box_slower_pct = float(box_range["slower"])
        self._box_faster_pct = float(box_range["faster"])

    def _effective(self, own: tuple[float, ...]) -> tuple[float, ...]:
        """Σ_t transfer[t][s] · own_t for each sport s in scope."""
        n = len(self.sports)
        return tuple(sum(self._transfer[t][s] * own[t] for t in range(n)) for s in range(n))

    def _workout_table(self, workout: Any) -> _WorkoutTable:
        own = tuple(float(getattr(workout.stimulus, s)) for s in self.sports)
        load = tuple(float(getattr(workout.fatigue_load, c)) for c in self.components)
        return _WorkoutTable(own, self._effective(own), load)

    def _check_contract(self) -> None:
        """P3 needs fitness after a step to rise with fitness before it: max slope of gain ≤ λ_s."""
        for i, sport in enumerate(self.sports):
            largest = max((t.eff[i] for t in self._workouts.values()), default=0.0)
            slope = self._curves[i].max_slope(largest)
            if slope > self._fitness_decay[i]:
                raise ConfigError(
                    f"diminishing_returns for {sport}: the gain curve falls faster with fitness "
                    f"(max slope {slope:.4g} at effective stimulus {largest:g}) than fitness decays "
                    f"(lambda {self._fitness_decay[i]:.4g}), so the model would not be monotone"
                )

    def _set_initial_state(self, inputs: PlanInputs) -> None:
        """Steady state of the athlete's recent weekly hours; hours outside the event are ignored.

        The floor sits the larger of fitness now and the reference fitness below the potential, so an
        athlete below the event's reference volume starts below their potential and earns the gap back
        with fitness; at or above the reference the floor is potential - fitness now (design section 2).
        """
        hours = inputs.profile.recent_weekly_hours
        daily = tuple(float(getattr(hours, s)) / _DAYS_PER_WEEK * self._recent_stimulus_per_hour
                      for s in self.sports)
        fitness = self.readiness.now
        self.z_floor: tuple[float, ...] = tuple(
            inputs.baseline.sports[s].potential_z - max(f, ref)
            for s, f, ref in zip(self.sports, fitness, self.readiness.reference))
        relieved = tuple(d / (1.0 + self._relief * f) for d, f in zip(daily, fitness))
        fatigue = tuple(
            sum(ell * k for ell, k in zip(relieved, self._recent_factor[c])) / (1.0 - mu)
            for c, mu in zip(self.components, self._fatigue_decay))
        self._initial: PhysioState = fitness + fatigue

    def _set_race_and_boxes(self, inputs: PlanInputs) -> None:
        """Keep what race prediction needs and pre-compute each sport's box range and minutes per z."""
        event = inputs.event_type
        segments = inputs.distributions.segments
        multi = tuple(s for s in event.segments if s != "total")
        self._race_order: tuple[str, ...] = multi or self.sports     # single-sport: its sport is the one split
        self._sport_curve = tuple(segments[event.segment_for(s)] for s in self.sports)
        self._transition_s = {k: float(v) for k, v in inputs.transition_seconds.items()}
        ranges, per_z = [], []
        for sport, dist, deficit in zip(self.sports, self._sport_curve, self.readiness.deficit()):
            # floor + fitness runs from the day-0 ability (before carry-over) up to the potential, so the range
            # reaches from `slower` below the first to `faster` beyond the second; neither depends on the block.
            # The deficit is the model's own (its config), so the start is floor + initial fitness.
            base = inputs.baseline.sports[sport]
            start_z = base.potential_z - deficit
            mpz = dist.minutes_per_z(start_z)
            if not mpz > 0.0:
                raise ValueError(f"the {sport} time curve is flat at the baseline, so it cannot size a box")
            # the time curve stops at the slowest 1 %: a start below it keeps its own z as the bottom of the
            # range, or every state between the start and the cap would share box 0
            lo = min(dist.time_to_z(dist.z_to_time(start_z) * (1.0 + self._box_slower_pct / 100.0)), start_z)
            hi = dist.time_to_z(base.potential_split_s * (1.0 - self._box_faster_pct / 100.0))
            ranges.append((lo, hi))
            per_z.append(mpz)
        self._box_range = tuple(ranges)
        self._minutes_per_z = tuple(per_z)

    # ---- AthleteModel ---------------------------------------------------------------------

    def initial_state(self, profile: Any = None, event: Any = None) -> PhysioState:
        """The athlete's state on day 0; the arguments are ignored (the inputs fixed it)."""
        return self._initial

    def step(self, state: PhysioState, day: date, workout: Workout) -> StepResult[PhysioState]:
        """One day: tomorrow's state, feasibility and cost. `day` is unused (P1: Markov)."""
        table = self._workouts.get(workout.id)
        if table is None:
            raise ValueError(f"workout {workout.id!r} is not in the catalogue this model was built with")
        own, eff, load = table
        n = len(own)
        fitness = state[:n]
        fatigue = state[n:]
        is_rest = workout.sport == "rest"

        if not is_rest:
            for o, base, per_z, f in zip(own, self._tolerance_base, self._tolerance_per_z, fitness):
                if o > 0.0 and o > base + per_z * f:
                    return StepResult(False, None, 0.0)

        next_fitness = tuple(
            lam * f + curve.gain(e, f)
            for lam, curve, e, f in zip(self._fitness_decay, self._curves, eff, fitness))

        total_own = sum(own)
        relief = 1.0
        if total_own > 0.0:
            relief = 1.0 / (1.0 + self._relief * (sum(o * f for o, f in zip(own, fitness)) / total_own))
        next_fatigue = tuple(
            mu * x + l * relief for mu, x, l in zip(self._fatigue_decay, fatigue, load))

        if not is_rest:
            for x, cap in zip(next_fatigue, self._fatigue_cap):
                if x > cap:
                    return StepResult(False, None, 0.0)

        exponent = self._cost_exponent
        cost = sum(w * (x / cap) ** exponent
                   for w, x, cap in zip(self._cost_weight, next_fatigue, self._fatigue_cap))
        return StepResult(True, next_fitness + next_fatigue, cost)

    def overnight(self, state: PhysioState) -> PhysioState:
        """The state after a rest day: every part decays, nothing is added."""
        n = len(self._fitness_decay)
        return (tuple(lam * f for lam, f in zip(self._fitness_decay, state[:n]))
                + tuple(mu * x for mu, x in zip(self._fatigue_decay, state[n:])))

    def race_splits(self, state: PhysioState) -> dict[str, float]:
        """Predicted split per race segment (sports from the model, transitions at their medians)."""
        n = len(self.sports)
        fitness, fatigue = state[:n], state[n:]
        carryover = self.readiness.carryover_penalty(fitness)      # from earlier legs below their reference fitness
        out: dict[str, float] = {}
        times: dict[str, float] = {}
        for i, sport in enumerate(self.sports):
            drag = sum(p * x / cap for p, x, cap in zip(self._race_penalty[i], fatigue, self._fatigue_cap))
            times[sport] = self._sport_curve[i].z_to_time(self.z_floor[i] + fitness[i] - drag - carryover[i])
        for seg in self._race_order:
            out[seg] = times[seg] if seg in times else self._transition_s[seg]
        return out

    def race_performance(self, state: PhysioState, event: Any = None, stratum: Any = None) -> float:
        """Predicted finish time in seconds; the arguments are ignored."""
        return sum(self.race_splits(state).values())

    def dominates(self, a: PhysioState, b: PhysioState) -> bool:
        n = len(self.sports)
        return (all(x >= y for x, y in zip(a[:n], b[:n]))
                and all(x <= y for x, y in zip(a[n:], b[n:])))

    def default_eps(self, scale: float = 1.0) -> PhysioEps:
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not math.isfinite(scale) or scale <= 0:
            raise ValueError(f"scale must be a finite number greater than 0, got {scale!r}")
        fitness = tuple((lo, hi, minutes / mpz * scale)
                        for (lo, hi), mpz, minutes in zip(self._box_range, self._minutes_per_z,
                                                         self._eps_fitness_minutes))
        fatigue = []
        for target, cap in zip(self._eps_fatigue_boxes, self._fatigue_cap):
            boxes = math.ceil(target / scale)
            fatigue.append((cap / boxes, boxes))
        return PhysioEps(fitness, tuple(fatigue))

    def box_key(self, state: PhysioState, eps: PhysioEps) -> tuple[int, ...]:
        n = len(self.sports)
        keys = []
        for floor, f, (lo, hi, width) in zip(self.z_floor, state[:n], eps.fitness):
            if hi == lo:
                keys.append(0)
            else:
                keys.append(int((min(max(floor + f, lo), hi) - lo) // width))
        for x, (width, boxes) in zip(state[n:], eps.fatigue):
            keys.append(min(boxes - 1, int(x // width)))
        return tuple(keys)

    # ---- batch (BatchModel): the scalar equations above, applied to columns ----------------

    def _check_states(self, states: np.ndarray) -> None:
        width = len(self.sports) + len(self.components)
        if not isinstance(states, np.ndarray) or states.dtype != np.float64 or states.ndim != 2 \
                or states.shape[1] != width:
            raise ValueError(
                f"states must be a 2-D float64 array with {width} columns, got "
                f"{getattr(states, 'dtype', type(states).__name__)} of shape {getattr(states, 'shape', None)}")

    def step_batch(self, states: np.ndarray, workout: Workout) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """`step` for every row of `states`: (feasible per row, next states and costs of the feasible rows).

        Every operation is `step`'s, applied to columns; where `step` calls the built-in `sum` on floats
        (the fitness-weighted mean, the cost) `_python_sum` reproduces it, so feasibility and fatigue
        are bit-identical to `step`, and fitness and cost differ at most in the last place (exp and **).
        """
        table = self._workouts.get(workout.id)
        if table is None:
            raise ValueError(f"workout {workout.id!r} is not in the catalogue this model was built with")
        self._check_states(states)
        own, eff, load = table
        n = len(own)
        rows = states.shape[0]
        is_rest = workout.sport == "rest"

        feasible = np.ones(rows, dtype=np.bool_)
        if not is_rest:
            for i, (o, base, per_z) in enumerate(zip(own, self._tolerance_base, self._tolerance_per_z)):
                if o > 0.0:
                    feasible &= ~(o > base + per_z * states[:, i])

        total_own = sum(own)
        relief: float | np.ndarray = 1.0
        if total_own > 0.0:
            weighted = _python_sum([o * states[:, i] for i, o in enumerate(own)])
            relief = 1.0 / (1.0 + self._relief * (weighted / total_own))
        next_fatigue = [mu * states[:, n + c] + ell * relief
                        for c, (mu, ell) in enumerate(zip(self._fatigue_decay, load))]

        if not is_rest:
            for x, cap in zip(next_fatigue, self._fatigue_cap):
                feasible &= ~(x > cap)

        kept = states[feasible]
        out = np.empty((kept.shape[0], states.shape[1]), dtype=np.float64)
        for i, (lam, curve, e) in enumerate(zip(self._fitness_decay, self._curves, eff)):
            f = kept[:, i]
            out[:, i] = lam * f + _gain_batch(curve, e, f)
        exponent = self._cost_exponent
        terms = []
        for c, (x, w, cap) in enumerate(zip(next_fatigue, self._cost_weight, self._fatigue_cap)):
            x = x[feasible]
            out[:, n + c] = x
            terms.append(w * (x / cap) ** exponent)
        costs = _python_sum(terms)
        return feasible, out, costs

    def box_count(self, eps: PhysioEps) -> int:
        """The number of boxes `eps` divides the state space into: every box index is below it."""
        count = math.prod(self._box_radices(eps))
        if count > _MAX_BOX_COUNT:
            raise EpsTooFine(f"eps gives {count} boxes, more than a box index can hold (2**62)")
        return count

    def box_index_batch(self, states: np.ndarray, eps: PhysioEps) -> np.ndarray:
        """One int64 per row, equal for two rows exactly when `box_key` gives them the same tuple.

        Mixed radix over box_key's per-dimension keys, in box_key's order.
        """
        # Fatigue is never negative on states the model produces (loads, relief and initial fatigue are
        # all non-negative), so every fatigue key lies in [0, boxes) and the mixed radix is injective.
        radices = self._box_radices(eps)
        self.box_count(eps)
        self._check_states(states)
        n = len(self.sports)
        index = np.zeros(states.shape[0], dtype=np.int64)
        for d, (floor, (lo, hi, width)) in enumerate(zip(self.z_floor, eps.fitness)):
            if hi == lo:
                key = np.zeros(states.shape[0], dtype=np.int64)
            else:
                clamped = np.minimum(np.maximum(floor + states[:, d], lo), hi)
                key = ((clamped - lo) // width).astype(np.int64)
            index = index * radices[d] + key
        for c, (width, boxes) in enumerate(eps.fatigue):
            key = np.minimum(states[:, n + c] // width, boxes - 1).astype(np.int64)
            index = index * radices[n + c] + key
        return index

    def _box_radices(self, eps: PhysioEps) -> list[int]:
        """Boxes per dimension, in box_key's order (fitness: the clamped range; fatigue: its box count)."""
        radices = [1 if hi == lo else int((hi - lo) // width) + 1 for lo, hi, width in eps.fitness]
        return radices + [int(boxes) for _, boxes in eps.fatigue]


def _python_sum(terms: Sequence[np.ndarray | float]) -> np.ndarray:
    """Elementwise `sum(terms)` exactly as CPython 3.12 sums floats: Neumaier compensated summation.

    The terms are added in order from 0.0 with a running compensation; the compensation is added at
    the end only when it is nonzero and finite (CPython's rule, so an infinite sum stays infinite).
    """
    total: np.ndarray | float = 0.0
    compensation: np.ndarray | float = 0.0
    with np.errstate(invalid="ignore", over="ignore"):      # inf terms: CPython is silent, so is this
        for x in terms:
            t = total + x
            compensation = compensation + np.where(np.abs(total) >= np.abs(x), (total - t) + x, (x - t) + total)
            total = t
        use = (compensation != 0.0) & np.isfinite(compensation)
        return np.asarray(np.where(use, total + compensation, total), dtype=np.float64)


def _gain_batch(curve: GainCurve, stimulus: float, fitness: np.ndarray) -> np.ndarray | float:
    """`GainCurve.gain(stimulus, f)` for every f in `fitness`, with the scalar formulas."""
    if stimulus == 0.0:
        return 0.0
    base = curve.gain_per_stimulus * stimulus
    if curve.family == "exponential":
        return base * np.exp(-fitness / curve.scale_z)
    if curve.family == "power":
        return base * (1.0 + fitness / curve.scale_z) ** -curve.power_exponent
    x = (fitness - curve.logistic_midpoint_z) / curve.scale_z
    e = np.exp(-np.abs(x))          # exp(-x) where x >= 0, exp(x) where x < 0: the two scalar branches
    return np.where(x >= 0.0, base * e / (1.0 + e), base / (1.0 + e))
