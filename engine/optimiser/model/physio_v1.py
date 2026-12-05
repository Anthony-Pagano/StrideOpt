"""PhysioModelV1: per-sport fitness and per-component fatigue (spec §6.3; design in the M3 plan).

State: fitness per sport in scope (event-type order), then fatigue per component in scope.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Any, NamedTuple

import numpy as np

from optimiser.catalogue.schema import Workout
from optimiser.model.interface import StepResult
from optimiser.config.loader import Config, ConfigError
from optimiser.model.parameters import components_in_scope, validate_parameters
from optimiser.model.readiness import Readiness, compute_readiness
from optimiser.model.response import GainCurve, gain_curve
from optimiser.profile.prepare import PlanInputs
from optimiser.model.batch import EpsTooFine, python_sum
from optimiser.events.quantiles import Z_MAX
from optimiser.model.load import ChronicLoad

PhysioState = tuple[float, ...]

_DAYS_PER_WEEK = 7

PRUNE_TABLE_POINTS = 4001     # the z-to-time table behind the pruning score: steps of about 0.00116 z over ±Z_MAX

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
        self.components: tuple[str, ...] = components_in_scope(self.sports)
        validate_parameters(self.sports, config)
        self._read_parameters(config)
        self._workouts = {w.id: self._workout_table(w) for w in inputs.workouts}
        self._check_contract()
        # from the model's own config, so the floor, the initial state and the carry-over agree with each other
        self.readiness: Readiness = compute_readiness(inputs.event_type, inputs.profile.recent_weekly_hours, config)
        self._set_initial_state(inputs)
        self._set_race_and_boxes(inputs)
        self._prune_tables: tuple[np.ndarray, ...] | None = None
        self._prune_float_lists: tuple[list[float], ...] | None = None

    # ---- construction helpers -------------------------------------------------------------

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
        floor = config.value("acwr_floor")
        rates = config.value("chronic_stimulus_per_hour")
        self._acwr_max = float(config.value("acwr_max"))
        self._acwr_soft = float(config.value("acwr_soft"))
        self._acwr_weight = float(config.value("acwr_cost_weight"))
        self._acwr_floor = tuple(float(floor[c]) for c in comps)
        self.chronic = ChronicLoad(
            sports, self._fitness_decay, self._curves, self._transfer, self._relief, comps, self._fatigue_decay,
            {c: self._recent_factor[c] for c in comps}, tuple(float(rates[s]) for s in sports))
        self._steady_memo: tuple[PhysioState, tuple[float, ...]] | None = None    # see `_steady_fatigue`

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

        # acute:chronic ratio per component, against the chronic load of the state before the step
        ratios = tuple(x / (s if s > floor else floor)
                       for x, s, floor in zip(next_fatigue, self._steady_fatigue(state, fitness), self._acwr_floor))
        if not is_rest:
            for r in ratios:
                if r > self._acwr_max:
                    return StepResult(False, None, 0.0)

        exponent = self._cost_exponent
        cost = sum(w * (x / cap) ** exponent
                   for w, x, cap in zip(self._cost_weight, next_fatigue, self._fatigue_cap))
        excess = tuple(r - self._acwr_soft if r > self._acwr_soft else 0.0 for r in ratios)
        cost = cost + self._acwr_weight * sum(e * e for e in excess)
        return StepResult(True, next_fitness + next_fatigue, cost)

    def _steady_fatigue(self, state: PhysioState, fitness: tuple[float, ...]) -> tuple[float, ...]:
        """`self.chronic.steady_fatigue(fitness)`, remembered for the last state object it was asked for.

        The searches step one state with every workout in turn, and the ratio's denominator depends only on
        the state, so it is computed once per state rather than once per workout. The memo is keyed by
        identity (it holds a reference to the state, so the identity cannot be reused) and is one tuple,
        replaced in a single assignment."""
        memo = self._steady_memo
        if memo is not None and memo[0] is state:
            return memo[1]
        steady = tuple(self.chronic.steady_fatigue(fitness))
        self._steady_memo = (state, steady)
        return steady

    def chronic_weekly_minutes(self, state: PhysioState) -> float:
        """The weekly minutes, over all sports, that would sustain the state's fitness (decision TL-1)."""
        return self.chronic.weekly_minutes(state[:len(self.sports)])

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

    def prune_score(self, state: PhysioState) -> float:
        """The predicted finish if the race were tomorrow morning, through a z-to-time table (seconds).

        Same arithmetic as `prune_score_batch`, in the same order, so the two agree bit for bit; within
        0.05 s of `race_performance(overnight(state))`.
        """
        n = len(self.sports)
        lists, inv_step = self._prune_lists()
        fit = [lam * f for lam, f in zip(self._fitness_decay, state[:n])]
        fat = [mu * x for mu, x in zip(self._fatigue_decay, state[n:])]
        ref = self.readiness.reference
        short = [min(1, max(0, 1 - fit[t] / ref[t])) if ref[t] > 0 else 0 for t in range(n)]
        times: dict[str, float] = {}
        for i, sport in enumerate(self.sports):
            drag = sum(p * x / cap for p, x, cap in zip(self._race_penalty[i], fat, self._fatigue_cap))
            carry = sum(self.readiness.carryover[t][i] * short[t] for t in range(i))
            z = self.z_floor[i] + fit[i] - drag - carry
            x = (min(max(z, -Z_MAX), Z_MAX) + Z_MAX) * inv_step
            k = min(int(x), PRUNE_TABLE_POINTS - 2)
            tab = lists[i]
            times[sport] = tab[k] + (x - k) * (tab[k + 1] - tab[k])
        return sum(times[seg] if seg in times else self._transition_s[seg] for seg in self._race_order)

    def _prune_lists(self) -> tuple[tuple[list[float], ...], float]:
        """The tables as lists of Python floats: `sum` only compensates Python floats, not numpy scalars."""
        tables, inv_step = self._prune_table()
        if self._prune_float_lists is None:
            self._prune_float_lists = tuple(t.tolist() for t in tables)
        return self._prune_float_lists, inv_step

    def _prune_table(self) -> tuple[tuple[np.ndarray, ...], float]:
        """Each sport's finish-time curve on an even z grid over [-Z_MAX, Z_MAX], built once per model."""
        if self._prune_tables is None:
            grid = np.linspace(-Z_MAX, Z_MAX, PRUNE_TABLE_POINTS)
            self._prune_tables = tuple(
                np.array([curve.z_to_time(float(z)) for z in grid], dtype=np.float64)
                for curve in self._sport_curve)
        return self._prune_tables, (PRUNE_TABLE_POINTS - 1) / (2 * Z_MAX)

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

    def layer_batch(self, states: np.ndarray) -> np.ndarray:
        """What `step_batch` needs of each row of `states` whatever the workout: the acute:chronic ratio's
        denominator per component (the steady fatigue, or the component's floor where that is larger), one
        column per component. The batch search computes it once per layer and passes the stepped rows of it
        to every workout's `step_batch`."""
        self._check_states(states)
        steady = self.chronic.steady_fatigue_batch(states[:, :len(self.sports)])
        if not steady:
            return np.empty((states.shape[0], 0), dtype=np.float64)
        return np.stack([np.where(s > floor, s, floor) for s, floor in zip(steady, self._acwr_floor)], axis=1)

    def step_batch(self, states: np.ndarray, workout: Workout,
                   layer: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """`step` for every row of `states`: (feasible per row, next states and costs of the feasible rows).

        `layer` is `layer_batch(states)`, computed by the caller once for many workouts (None: computed here).

        Every operation is `step`'s, applied to columns; where `step` calls the built-in `sum` on floats
        (the fitness-weighted mean, the chronic load, the cost) `python_sum` reproduces it, so fatigue is
        bit-identical to `step`, and fitness and cost differ at most in the last place (exp and **).
        Feasibility is bit-identical too where NumPy's `exp` and powers agree with `math`'s: the
        acute:chronic denominator uses them (decisions M4-4, TL-3).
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
            weighted = python_sum([o * states[:, i] for i, o in enumerate(own)])
            relief = 1.0 / (1.0 + self._relief * (weighted / total_own))
        next_fatigue = [mu * states[:, n + c] + ell * relief
                        for c, (mu, ell) in enumerate(zip(self._fatigue_decay, load))]

        if not is_rest:
            for x, cap in zip(next_fatigue, self._fatigue_cap):
                feasible &= ~(x > cap)

        if layer is None:
            layer = self.layer_batch(states)
        elif layer.shape != (rows, len(self.components)):
            raise ValueError(f"layer must have shape {(rows, len(self.components))}, got {layer.shape}")
        ratios = [x / layer[:, c] for c, x in enumerate(next_fatigue)]
        if not is_rest:
            for r in ratios:
                feasible &= ~(r > self._acwr_max)

        kept = states[feasible]
        out = np.empty((kept.shape[0], states.shape[1]), dtype=np.float64)
        for i, (lam, curve, e) in enumerate(zip(self._fitness_decay, self._curves, eff)):
            f = kept[:, i]
            out[:, i] = lam * f + curve.gain_batch(e, f)
        exponent = self._cost_exponent
        terms = []
        for c, (x, w, cap) in enumerate(zip(next_fatigue, self._cost_weight, self._fatigue_cap)):
            x = x[feasible]
            out[:, n + c] = x
            terms.append(w * (x / cap) ** exponent)
        costs = python_sum(terms)
        above = [(r > self._acwr_soft)[feasible] for r in ratios]
        if any(a.any() for a in above):         # else every excess is 0.0 and adding 0.0 leaves the costs as they are
            excess = [np.where(a, r[feasible] - self._acwr_soft, 0.0) for a, r in zip(above, ratios)]
            costs = costs + self._acwr_weight * python_sum([e * e for e in excess])
        return feasible, out, costs

    def chronic_weekly_minutes_batch(self, states: np.ndarray) -> np.ndarray:
        """`chronic_weekly_minutes` for every row of `states`."""
        self._check_states(states)
        return self.chronic.weekly_minutes_batch(states[:, :len(self.sports)])

    def prune_score_batch(self, states: np.ndarray) -> np.ndarray:
        """`prune_score` for every row of `states`, bit for bit. No matrix products: they reorder the sums."""
        self._check_states(states)
        n = len(self.sports)
        tables, inv_step = self._prune_table()
        fit = [lam * states[:, i] for i, lam in enumerate(self._fitness_decay)]
        fat = [mu * states[:, n + c] for c, mu in enumerate(self._fatigue_decay)]
        ref = self.readiness.reference
        zeros = np.zeros(states.shape[0])
        short = [np.minimum(1, np.maximum(0, 1 - fit[t] / ref[t])) if ref[t] > 0 else zeros for t in range(n)]
        times: dict[str, np.ndarray] = {}
        for i, sport in enumerate(self.sports):
            drag = python_sum([p * x / cap for p, x, cap in zip(self._race_penalty[i], fat, self._fatigue_cap)])
            carry = python_sum([self.readiness.carryover[t][i] * short[t] for t in range(i)])
            z = self.z_floor[i] + fit[i] - drag - carry
            x = (np.minimum(np.maximum(z, -Z_MAX), Z_MAX) + Z_MAX) * inv_step
            k = np.minimum(x.astype(np.int64), PRUNE_TABLE_POINTS - 2)
            tab = tables[i]
            times[sport] = tab[k] + (x - k) * (tab[k + 1] - tab[k])
        return python_sum([times[seg] if seg in times else np.full(states.shape[0], self._transition_s[seg])
                           for seg in self._race_order])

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
