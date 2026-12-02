"""PhysioModelV1: per-sport fitness and per-component fatigue (spec §6.3; design in the M3 plan).

State: fitness per sport in scope (event-type order), then fatigue per component in scope.
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any, NamedTuple

from optimiser.model.interface import StepResult
from optimiser.config.loader import Config, ConfigError
from optimiser.model.response import GainCurve, gain_curve, steady_state_fitness
from optimiser.profile.prepare import PlanInputs

PhysioState = tuple[float, ...]

_DAYS_PER_WEEK = 7


class _WorkoutTable(NamedTuple):
    own: tuple[float, ...]     # own_s(w): the workout's stimulus per sport in scope
    eff: tuple[float, ...]     # eff_s(w): Σ_t transfer[t][s] · stim_t(w), per sport in scope
    load: tuple[float, ...]    # load_c(w): fatigue load per component in scope


class PhysioModelV1:
    def __init__(self, inputs: PlanInputs, config: Config) -> None:
        self.sports: tuple[str, ...] = tuple(inputs.event_type.sports)
        self.components: tuple[str, ...] = ("overall", "legs") + (("upper",) if "swim" in self.sports else ())
        self._read_parameters(config)
        self._workouts = {w.id: self._workout_table(w) for w in inputs.workouts}
        self._check_contract()
        self._set_initial_state(inputs)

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
        """Steady state of the athlete's recent weekly hours; hours outside the event are ignored."""
        hours = inputs.profile.recent_weekly_hours
        daily = tuple(float(getattr(hours, s)) / _DAYS_PER_WEEK * self._recent_stimulus_per_hour
                      for s in self.sports)
        fitness = tuple(steady_state_fitness(curve, decay, eff)
                        for curve, decay, eff in zip(self._curves, self._fitness_decay, self._effective(daily)))
        self.z_floor: tuple[float, ...] = tuple(
            inputs.baseline.sports[s].z - f for s, f in zip(self.sports, fitness))
        relieved = tuple(d / (1.0 + self._relief * f) for d, f in zip(daily, fitness))
        fatigue = tuple(
            sum(ell * k for ell, k in zip(relieved, self._recent_factor[c])) / (1.0 - mu)
            for c, mu in zip(self.components, self._fatigue_decay))
        self._initial: PhysioState = fitness + fatigue

    # ---- AthleteModel ---------------------------------------------------------------------

    def initial_state(self, profile: Any = None, event: Any = None) -> PhysioState:
        """The athlete's state on day 0; the arguments are ignored (the inputs fixed it)."""
        return self._initial

    def step(self, state: PhysioState, day: date, workout: Any) -> StepResult[PhysioState]:
        """One day: tomorrow's state, feasibility and cost. `day` is unused (P1: Markov)."""
        table = self._workouts.get(workout.id)
        if table is None:
            raise ValueError(f"workout {workout.id!r} is not in the catalogue this model was built with")
        own, eff, load = table
        n = len(own)
        fitness = state[:n]
        fatigue = state[n:]

        next_fitness = tuple(
            lam * f + curve.gain(e, f)
            for lam, curve, e, f in zip(self._fitness_decay, self._curves, eff, fitness))

        total_own = sum(own)
        relief = 1.0
        if total_own > 0.0:
            relief = 1.0 / (1.0 + self._relief * (sum(o * f for o, f in zip(own, fitness)) / total_own))
        next_fatigue = tuple(
            mu * x + l * relief for mu, x, l in zip(self._fatigue_decay, fatigue, load))

        if workout.sport != "rest":
            for o, base, per_z, f in zip(own, self._tolerance_base, self._tolerance_per_z, fitness):
                if o > 0.0 and o > base + per_z * f:
                    return StepResult(False, None, 0.0)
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
