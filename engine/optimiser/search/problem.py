from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from optimiser.model.interface import AthleteModel, WorkoutLike


class NoFeasibleSchedule(Exception):
    """No schedule satisfies the feasibility, weekly-ceiling and one-session-per-full-week rules."""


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
        for w in self.workouts:
            if w.duration_min < 0 or w.duration_min % 15 != 0:
                raise ValueError(
                    f"duration_min must be a non-negative multiple of 15, "
                    f"got {w.duration_min} for workout {w.id!r}")
        if self.ceiling_minutes < 0:
            raise ValueError(f"ceiling_minutes must be non-negative, got {self.ceiling_minutes}")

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


@dataclass(frozen=True)
class SearchResult:
    qualified: bool
    predicted_seconds: float
    total_cost: float
    schedule: tuple[str, ...]      # workout id per slot, length D
    meta: SearchMeta


def weekly_minutes(problem: SearchProblem, schedule: Sequence[str]) -> list[tuple[date, int]]:
    """(Monday of the week, minutes used) for each calendar week touched by the block, in order."""
    minutes = {w.id: w.duration_min for w in problem.workouts}
    weeks: dict[date, int] = {}
    for d, wid in enumerate(schedule):
        day = problem.start_date + timedelta(days=d)
        monday = day - timedelta(days=day.weekday())
        weeks[monday] = weeks.get(monday, 0) + minutes[wid]
    return list(weeks.items())
