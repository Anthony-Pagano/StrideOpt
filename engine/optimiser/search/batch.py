"""The ε search of `dp.solve`, advancing a whole layer of labels per NumPy call (spec §7.2–7.5).

Same transitions, Sunday rule, pruning rule, final selection and backpointer layout as `dp.solve`
in ε mode; only the representation changes: a layer is three arrays instead of a list of labels.
"""
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import numpy as np

from optimiser.model.batch import BatchModel
from optimiser.search.problem import (
    NoFeasibleSchedule, SearchMeta, SearchProblem, SearchResult)

_INT64_MAX = int(np.iinfo(np.int64).max)
_UINT32_ROWS = int(np.iinfo(np.uint32).max) + 1     # a uint32 parent index can address this many rows


class EpsTooFine(ValueError):
    """ε divides the state space into more boxes than the batch search's int64 group key can number.

    The reference search (`dp.solve`) keys boxes by tuples and has no such limit, so a caller can
    fall back to it for this ε."""


def check_parent_index(rows: int) -> None:
    """Refuse a layer whose rows a uint32 parent index cannot address (the reference raises too)."""
    if rows > _UINT32_ROWS:
        raise OverflowError(f"a layer of {rows} labels cannot be addressed by a uint32 parent index")


def solve_batch(problem: SearchProblem, eps: Any,
                progress: Callable[[int, int], None] | None = None) -> SearchResult:
    """`solve(problem, "eps", eps)` on arrays: the same labels in every layer, the same schedule."""
    t0 = time.perf_counter()
    model = problem.model
    if not isinstance(model, BatchModel):
        raise TypeError(f"solve_batch needs a model with the batch methods (BatchModel), "
                        f"got {type(model).__name__}")
    if eps is None:
        raise ValueError("eps mode needs an eps value")

    d_total = problem.num_days
    ceiling = problem.ceiling_units
    workouts = problem.workouts
    k = len(workouts)
    units = [w.duration_min // 15 for w in workouts]
    box_count = model.box_count(eps)
    if (ceiling + 1) * box_count > _INT64_MAX:
        raise EpsTooFine(f"eps gives {box_count} boxes; with a weekly ceiling of {ceiling} units the "
                         f"(week counter, box) group key does not fit in int64")

    states = np.asarray(problem.initial_state, dtype=np.float64).reshape(1, -1)
    width = states.shape[1]
    week = np.zeros(1, dtype=np.int64)
    cost = np.zeros(1, dtype=np.float64)
    parents: list[np.ndarray] = []
    codes: list[np.ndarray] = []
    sizes: list[int] = []

    for d in range(d_total):
        day = problem.start_date + timedelta(days=d)

        # 1. candidates per workout: (parent row, code, next state, week counter, running cost)
        rec_parent: list[np.ndarray] = []
        rec_code: list[np.ndarray] = []
        rec_state: list[np.ndarray] = []
        rec_week: list[np.ndarray] = []
        rec_cost: list[np.ndarray] = []
        for c, w in enumerate(workouts):
            eligible = np.flatnonzero(week + units[c] <= ceiling)
            if eligible.size == 0:
                continue
            feasible, next_states, step_costs = model.step_batch(states[eligible], w)
            p = eligible[feasible]
            rec_parent.append(p)
            rec_code.append(np.full(p.size, c, dtype=np.int64))
            rec_state.append(next_states)
            rec_week.append(week[p] + units[c])
            rec_cost.append(cost[p] + step_costs)

        if rec_parent:
            parent = np.concatenate(rec_parent)
            code = np.concatenate(rec_code)
            nxt = np.concatenate(rec_state)
            nweek = np.concatenate(rec_week)
            ncost = np.concatenate(rec_cost)
        else:
            parent = np.zeros(0, dtype=np.int64)
            code = np.zeros(0, dtype=np.int64)
            nxt = np.zeros((0, width), dtype=np.float64)
            nweek = np.zeros(0, dtype=np.int64)
            ncost = np.zeros(0, dtype=np.float64)

        # 2. generation order of the reference search: parent first, then workout code
        order = np.argsort(parent.astype(np.int64) * k + code, kind="stable")
        parent, code, nxt, nweek, ncost = parent[order], code[order], nxt[order], nweek[order], ncost[order]

        # 3. Sunday closes the calendar week
        if day.weekday() == 6:
            if d >= 6:                      # its Monday is a slot, so the week is full
                keep = nweek > 0
                parent, code, nxt, nweek, ncost = parent[keep], code[keep], nxt[keep], nweek[keep], ncost[keep]
            nweek = np.zeros_like(nweek)

        # 4. ε pruning: cheapest per (week counter, box), earliest on a cost tie, survivors in order
        if parent.size:
            group = nweek * box_count + model.box_index_batch(nxt, eps)
            position = np.arange(parent.size)
            ranked = np.lexsort((position, ncost, group))
            sorted_group = group[ranked]
            first = np.ones(ranked.size, dtype=np.bool_)
            first[1:] = sorted_group[1:] != sorted_group[:-1]
            survivors = np.sort(ranked[first])
            parent, code, nxt, nweek, ncost = (parent[survivors], code[survivors], nxt[survivors],
                                               nweek[survivors], ncost[survivors])

        # 5. an empty layer ends the search
        if parent.size == 0:
            raise NoFeasibleSchedule(
                f"eps mode found no schedule satisfying the feasibility, weekly-ceiling and "
                f"one-session-per-full-week rules up to {day.isoformat()}; eps merging can "
                f"discard the only labels able to meet the weekly rules, so exact mode "
                f"(or a finer eps) may find one")

        # 6. backpointers (a parent indexes the previous layer, which has states.shape[0] rows)
        check_parent_index(states.shape[0])
        parents.append(parent.astype(np.uint32))
        codes.append(code.astype(np.uint8))
        sizes.append(int(parent.size))
        states, week, cost = nxt, nweek, ncost
        if progress is not None:
            progress(d + 1, d_total)

    best_key: tuple | None = None
    best = 0
    best_time = 0.0
    for i, row in enumerate(states):
        label_cost = float(cost[i])
        time_s = model.race_performance(model.overnight(tuple(row.tolist())), problem.event, problem.stratum)
        key = ((0, label_cost, time_s) if time_s <= problem.goal_seconds
               else (1, time_s, label_cost))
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
        total_cost=float(cost[best]),
        schedule=tuple(workouts[c].id for c in chosen),
        meta=SearchMeta(mode="eps", eps=repr(eps), layers=d_total,
                        max_labels=max(sizes), labels_per_layer=tuple(sizes),
                        runtime_s=time.perf_counter() - t0))
