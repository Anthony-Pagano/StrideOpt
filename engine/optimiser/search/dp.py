import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any, Literal

import numpy as np

from optimiser.search.labels import Candidate, prune_eps, prune_exact
from optimiser.search.problem import (
    NoFeasibleSchedule, SearchMeta, SearchProblem, SearchResult)


def solve(problem: SearchProblem,
          mode: Literal["exact", "eps"] = "exact",
          eps: Any = None,
          progress: Callable[[int, int], None] | None = None) -> SearchResult:
    """Layered DP over the days of the block (spec §7.1–7.5, §7.7)."""
    if mode == "eps":
        if eps is None:
            raise ValueError("eps mode needs an eps value")
    elif mode == "exact":
        if eps is not None:
            raise ValueError("exact mode takes no eps value")
    else:
        raise ValueError(f"mode must be 'exact' or 'eps', got {mode!r}")

    t0 = time.perf_counter()
    model = problem.model
    d_total = problem.num_days
    ceiling = problem.ceiling_units
    units = [w.duration_min // 15 for w in problem.workouts]

    layer: list[Candidate] = [Candidate(problem.initial_state, 0, 0.0, 0, 0)]
    parents: list[np.ndarray] = []
    codes: list[np.ndarray] = []
    sizes: list[int] = []

    for d in range(d_total):
        day = problem.start_date + timedelta(days=d)
        cands: list[Candidate] = []
        for i, label in enumerate(layer):
            for c, w in enumerate(problem.workouts):
                week_units = label.week_units + units[c]
                if week_units > ceiling:
                    continue
                r = model.step(label.state, day, w)
                if not r.feasible:
                    continue
                cands.append(Candidate(r.next_state, week_units, label.cost + r.cost, i, c))

        if day.weekday() == 6:              # Sunday closes the calendar week
            if d >= 6:                      # its Monday is a slot, so the week is full
                cands = [c for c in cands if c.week_units > 0]
            cands = [c._replace(week_units=0) for c in cands]

        layer = prune_exact(cands, model) if mode == "exact" else prune_eps(cands, model, eps)
        if not layer:
            if mode == "eps":
                raise NoFeasibleSchedule(
                    f"eps mode found no schedule satisfying the feasibility, weekly-ceiling and "
                    f"one-session-per-full-week rules up to {day.isoformat()}; eps merging can "
                    f"discard the only labels able to meet the weekly rules, so exact mode "
                    f"(or a finer eps) may find one")
            raise NoFeasibleSchedule(
                f"no schedule satisfies the feasibility, weekly-ceiling and "
                f"one-session-per-full-week rules up to {day.isoformat()}")

        parents.append(np.fromiter((c.parent for c in layer), dtype=np.uint32, count=len(layer)))
        codes.append(np.fromiter((c.code for c in layer), dtype=np.uint8, count=len(layer)))
        sizes.append(len(layer))
        if progress is not None:
            progress(d + 1, d_total)

    best_key: tuple | None = None
    best = 0
    best_time = 0.0
    for i, label in enumerate(layer):
        time_s = model.race_performance(model.overnight(label.state), problem.event, problem.stratum)
        key = ((0, label.cost, time_s) if time_s <= problem.goal_seconds
               else (1, time_s, label.cost))
        if best_key is None or key < best_key:
            best_key, best, best_time = key, i, time_s

    chosen: list[int] = []
    idx = best
    for d in range(d_total - 1, -1, -1):
        chosen.append(int(codes[d][idx]))
        idx = int(parents[d][idx])
    chosen.reverse()

    return SearchResult(
        qualified=best_key[0] == 0,
        predicted_seconds=best_time,
        total_cost=layer[best].cost,
        schedule=tuple(problem.workouts[c].id for c in chosen),
        meta=SearchMeta(mode=mode, eps=repr(eps) if mode == "eps" else None, layers=d_total,
                        max_labels=max(sizes), labels_per_layer=tuple(sizes),
                        runtime_s=time.perf_counter() - t0))
