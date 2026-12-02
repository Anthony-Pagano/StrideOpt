from datetime import date
from typing import Any, NamedTuple, Protocol


class WorkoutLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def duration_min(self) -> int: ...


class StepResult[S](NamedTuple):
    feasible: bool
    next_state: S | None      # None iff not feasible
    cost: float               # 0.0 when not feasible


class AthleteModel[S, W](Protocol):
    def initial_state(self, profile: Any, event: Any) -> S: ...
    def step(self, state: S, day: date, workout: W) -> StepResult[S]: ...
    def overnight(self, state: S) -> S: ...
    def race_performance(self, state: S, event: Any, stratum: Any) -> float: ...
    def dominates(self, a: S, b: S) -> bool: ...     # reflexive: dominates(a, a) is True
    def box_key(self, state: S, eps: Any) -> tuple: ...
