from dataclasses import dataclass
from datetime import date
from typing import Any

from optimiser.model.interface import StepResult

ToyState = tuple[float, float]          # (fitness, fatigue)


@dataclass(frozen=True)
class ToyWorkout:
    id: str
    duration_min: int
    gain: float
    load: float
    sport: str = "toy"      # the key of a session cap in the search's week rules (spec §7.2.1)


@dataclass(frozen=True)
class ToyEps:
    fitness: float
    fatigue: float


@dataclass(frozen=True)
class ToyModel:
    fitness_decay: float
    fatigue_decay: float
    fatigue_cap: float
    fitness_cap: float
    base_time_s: float
    seconds_per_fitness: float
    race_fatigue_penalty_s: float
    initial_fitness: float
    initial_fatigue: float
    chronic_minutes_per_fitness: float = 15.0

    def initial_state(self, profile: Any, event: Any) -> ToyState:
        return (self.initial_fitness, self.initial_fatigue)

    def step(self, state: ToyState, day: date, workout: ToyWorkout) -> StepResult[ToyState]:
        fit, fat = state
        pre = max(0, fat - self.fatigue_decay)
        new_fat = pre + workout.load
        if new_fat > self.fatigue_cap:
            return StepResult(False, None, 0.0)
        new_fit = min(self.fitness_cap, max(0, fit - self.fitness_decay) + workout.gain)
        return StepResult(True, (new_fit, new_fat), new_fat)

    def chronic_weekly_minutes(self, state: ToyState) -> float:
        """Weekly minutes the state's fitness stands for: linear in fitness, so non-decreasing in it, as the
        search's week cap needs (spec §7.2.1). A test rule for checking the week cap, not physiology."""
        return self.chronic_minutes_per_fitness * state[0]

    def overnight(self, state: ToyState) -> ToyState:
        fit, fat = state
        return (max(0, fit - self.fitness_decay), max(0, fat - self.fatigue_decay))

    def race_performance(self, state: ToyState, event: Any, stratum: Any) -> float:
        fit, fat = state
        return (self.base_time_s - self.seconds_per_fitness * fit
                + self.race_fatigue_penalty_s * fat)

    def prune_score(self, state: ToyState) -> float:
        """The predicted finish if the race were tomorrow morning."""
        return self.race_performance(self.overnight(state), None, None)

    def dominates(self, a: ToyState, b: ToyState) -> bool:
        return a[0] >= b[0] and a[1] <= b[1]

    def box_key(self, state: ToyState, eps: ToyEps) -> tuple:
        fit, fat = state
        return (int(min(fit, self.fitness_cap) // eps.fitness),
                int(min(fat, self.fatigue_cap) // eps.fatigue))
