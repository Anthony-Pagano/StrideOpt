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
    """An athlete model the search can optimise over (spec §6.1).

    States are opaque to the search: it only passes them back to the model and compares them
    through `dominates` and `box_key`.

    Contract any implementation must satisfy for the search to be exact:

    - P1 Markov: `step` depends only on (state, day, workout); no access to history.
    - P2 Non-negative cost: `step` cost is >= 0.
    - P3 Monotonicity: if `dominates(a, b)`, then for every workout `b` feasible implies `a`
      feasible, `dominates(next(a), next(b))`, `cost(a) <= cost(b)`, and
      `race_performance(a) <= race_performance(b)`.
    - P4 Fixed ranges: the ranges `box_key` uses do not depend on the block length D.

    The search also relies on three points spec §6.1 does not spell out:

    - (a) `overnight` is monotone: `dominates(a, b)` implies `dominates(overnight(a), overnight(b))`.
    - (b) `dominates` is reflexive (and should be transitive: a partial order).
    - (c) `step` cost is finite (no NaN or inf), and `box_key` returns a hashable tuple.
    """

    def initial_state(self, profile: Any, event: Any) -> S: ...
    def step(self, state: S, day: date, workout: W) -> StepResult[S]: ...
    def overnight(self, state: S) -> S: ...
    def race_performance(self, state: S, event: Any, stratum: Any) -> float: ...
    def dominates(self, a: S, b: S) -> bool: ...     # reflexive: dominates(a, a) is True
    def box_key(self, state: S, eps: Any) -> tuple: ...
    def prune_score(self, state: S) -> float: ...    # lower is fitter; used only when keep="fittest"
