"""The ε search of `dp.solve`, advancing a whole layer of labels per NumPy call (spec §7.2–7.5).

Same transitions, week rules, week-close checks, pruning rule, final selection and backpointer layout
as `dp.solve` in ε mode; only the representation changes: a layer is three arrays instead of a list
of labels. The week cap compares the same numbers as `dp.solve` (`chronic_weekly_minutes_batch` is
`chronic_weekly_minutes` row by row), so the two searches keep the same labels (decision M4-2).
"""
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import numpy as np

from optimiser.model.batch import BatchModel, EpsTooFine  # EpsTooFine is re-exported here
from optimiser.search.labels import final_pick
from optimiser.search.problem import (
    Keep, NoFeasibleSchedule, SearchMeta, SearchProblem, SearchResult, check_state_free_rules, empty_layer_message,
    monday_of, needed_week_units, rule_text)

_STAGES = ("session_cap", "ceiling", "week_cap", "model")     # the per-workout checks of spec §7.2, in order

_INT64_MAX = int(np.iinfo(np.int64).max)
_UINT32_ROWS = int(np.iinfo(np.uint32).max) + 1     # a uint32 parent index can address this many rows


def check_parent_index(rows: int) -> None:
    """Refuse a layer whose rows a uint32 parent index cannot address (the reference raises too)."""
    if rows > _UINT32_ROWS:
        raise OverflowError(f"a layer of {rows} labels cannot be addressed by a uint32 parent index")


def solve_batch(problem: SearchProblem, eps: Any,
                progress: Callable[[int, int], None] | None = None,
                keep: Keep = "cheapest") -> SearchResult:
    """`solve(problem, "eps", eps)` on arrays: the same labels in every layer, the same schedule."""
    if keep not in ("cheapest", "fittest"):
        raise ValueError(f"keep must be 'cheapest' or 'fittest', got {keep!r}")
    t0 = time.perf_counter()
    model = problem.model
    if not isinstance(model, BatchModel):
        raise TypeError(f"solve_batch needs a model with the batch methods (BatchModel), "
                        f"got {type(model).__name__}")
    if eps is None:
        raise ValueError("eps mode needs an eps value")
    check_state_free_rules(problem)

    d_total = problem.num_days
    ceiling = problem.ceiling_units
    workouts = problem.workouts
    k = len(workouts)
    units = [w.duration_min // 15 for w in workouts]
    needs = needed_week_units(problem)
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

    rules = problem.rules
    week_capped = False             # the week cap refused a workout earlier this week (for the error message)

    for d in range(d_total):
        day = problem.start_date + timedelta(days=d)
        if day.weekday() == 0:
            week_capped = False
        fraction = rules.week_cap_fraction[d] if rules is not None else None
        floor = rules.cap_floor_minutes(monday_of(day)) if rules is not None else 0.0
        session_caps = rules.session_cap_minutes[d] if rules is not None else None
        need = needs[d]
        chronic: np.ndarray | None = None
        layer = model.layer_batch(states)       # once per layer: what every workout's step needs of the states
        passed = [0] * len(_STAGES)

        # 1. candidates per workout: (parent row, code, next state, week counter, running cost)
        rec_parent: list[np.ndarray] = []
        rec_code: list[np.ndarray] = []
        rec_state: list[np.ndarray] = []
        rec_week: list[np.ndarray] = []
        rec_cost: list[np.ndarray] = []
        for c, w in enumerate(workouts):
            if (session_caps is not None and session_caps.get(w.sport) is not None
                    and w.duration_min > session_caps[w.sport]):        # late long-session cap
                continue
            passed[0] += week.size
            eligible = np.flatnonzero(week + units[c] <= ceiling)       # weekly ceiling
            passed[1] += eligible.size
            # week cap, from the state before the step and never below the week's minimum or cap floor
            if fraction is not None and units[c] > 0 and eligible.size:
                if chronic is None:
                    chronic = model.chronic_weekly_minutes_batch(states)
                within = (week[eligible] + units[c]) * 15 <= np.maximum(fraction * chronic[eligible], floor)
                if not within.all():
                    week_capped = True
                eligible = eligible[within]
            passed[2] += eligible.size
            if eligible.size == 0:
                continue
            feasible, next_states, step_costs = model.step_batch(states[eligible], w, layer[eligible])     # the model
            p = eligible[feasible]
            passed[3] += p.size
            rec_parent.append(p)
            rec_code.append(np.full(p.size, c, dtype=np.int64))
            rec_state.append(next_states)
            rec_week.append(week[p] + units[c])
            rec_cost.append(cost[p] + step_costs)
        cause = next((rule for rule, n in zip(_STAGES, passed) if n == 0), None)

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

        # 3. the week's minimum still within reach (on the day that closes the week: reached), then on a
        # Sunday, which closes the week, the one-session rule
        if need > 0 and parent.size:
            alive = nweek >= need
            parent, code, nxt, nweek, ncost = parent[alive], code[alive], nxt[alive], nweek[alive], ncost[alive]
            if parent.size == 0:
                cause = "minimum"
        if day.weekday() == 6:
            if d >= 6 and parent.size:              # its Monday is a slot, so the week is full
                alive = nweek > 0
                parent, code, nxt, nweek, ncost = parent[alive], code[alive], nxt[alive], nweek[alive], ncost[alive]
                if parent.size == 0:
                    cause = "one_session"
            nweek = np.zeros_like(nweek)

        # 4. ε pruning: cheapest per (week counter, box), earliest on a cost tie, survivors in order; with
        # keep="fittest" the lowest prune score, ties to the cheaper, then the earlier
        if parent.size:
            group = nweek * box_count + model.box_index_batch(nxt, eps)
            position = np.arange(parent.size)
            if keep == "fittest":
                ranked = np.lexsort((position, ncost, model.prune_score_batch(nxt), group))
            else:
                ranked = np.lexsort((position, ncost, group))
            sorted_group = group[ranked]
            first = np.ones(ranked.size, dtype=np.bool_)
            first[1:] = sorted_group[1:] != sorted_group[:-1]
            survivors = np.sort(ranked[first])
            parent, code, nxt, nweek, ncost = (parent[survivors], code[survivors], nxt[survivors],
                                               nweek[survivors], ncost[survivors])

        # 5. an empty layer ends the search
        if parent.size == 0:
            first_week = monday_of(day) <= problem.start_date
            raise NoFeasibleSchedule(
                empty_layer_message(rule_text(problem, cause, day, week_capped), day, True, cause,
                                    first_week=first_week), cause, first_week)

        # 6. backpointers (a parent indexes the previous layer, which has states.shape[0] rows)
        check_parent_index(states.shape[0])
        parents.append(parent.astype(np.uint32))
        codes.append(code.astype(np.uint8))
        sizes.append(int(parent.size))
        states, week, cost = nxt, nweek, ncost
        if progress is not None:
            progress(d + 1, d_total)

    times = [model.race_performance(model.overnight(tuple(row.tolist())), problem.event, problem.stratum)
             for row in states]
    best, qualified = final_pick(times, [float(x) for x in cost], problem.goal_seconds,
                                 rules.pick_tolerance if rules is not None else 0.0)

    chosen: list[int] = []
    idx = best
    for d in range(d_total - 1, -1, -1):
        chosen.append(int(codes[d][idx]))
        idx = int(parents[d][idx])
    chosen.reverse()

    return SearchResult(
        qualified=qualified,
        predicted_seconds=times[best],
        total_cost=float(cost[best]),
        schedule=tuple(workouts[c].id for c in chosen),
        meta=SearchMeta(mode="eps", eps=repr(eps), layers=d_total,
                        max_labels=max(sizes), labels_per_layer=tuple(sizes),
                        runtime_s=time.perf_counter() - t0, keep=keep))
