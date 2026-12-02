import time
from datetime import timedelta

from optimiser.search.problem import (
    NoFeasibleSchedule, SearchMeta, SearchProblem, SearchResult)


def brute_force(problem: SearchProblem, max_schedules: int = 10_000_000) -> SearchResult:
    """Exhaustive reference search (the oracle for the DP search)."""
    t0 = time.perf_counter()
    k = len(problem.workouts)
    d_total = problem.num_days
    if k ** d_total > max_schedules:
        raise ValueError(
            f"{k}**{d_total} schedules exceeds max_schedules={max_schedules}")

    # Week group of each slot, from the ISO (year, week) of its date.
    keys = [(problem.start_date + timedelta(days=d)).isocalendar()[:2] for d in range(d_total)]
    group_of: list[int] = []
    group_keys: list[tuple[int, int]] = []
    for key in keys:
        if not group_keys or group_keys[-1] != key:
            group_keys.append(key)
        group_of.append(len(group_keys) - 1)
    slots_in_group = [group_of.count(g) for g in range(len(group_keys))]
    ceiling = problem.ceiling_units * 15

    model = problem.model
    durations = [w.duration_min for w in problem.workouts]
    best_key: tuple | None = None
    best: tuple[tuple[int, ...], float, float] | None = None
    evaluated = 0
    codes: list[int] = []

    def finish(state, cost: float) -> None:
        nonlocal best_key, best, evaluated
        minutes = [0] * len(group_keys)
        for d, c in enumerate(codes):
            minutes[group_of[d]] += durations[c]
        for g, m in enumerate(minutes):
            if m > ceiling or (slots_in_group[g] == 7 and m == 0):
                return
        evaluated += 1
        time_s = model.race_performance(model.overnight(state), problem.event, problem.stratum)
        key = (0, cost, time_s) if time_s <= problem.goal_seconds else (1, time_s, cost)
        if best_key is None or key < best_key:
            best_key = key
            best = (tuple(codes), cost, time_s)

    def dfs(d: int, state, cost: float) -> None:
        if d == d_total:
            finish(state, cost)
            return
        day = problem.start_date + timedelta(days=d)
        for c, w in enumerate(problem.workouts):
            step = model.step(state, day, w)
            if not step.feasible:
                continue
            codes.append(c)
            dfs(d + 1, step.next_state, cost + step.cost)
            codes.pop()

    dfs(0, problem.initial_state, 0.0)

    if best is None:
        raise NoFeasibleSchedule(
            "no schedule satisfies the feasibility, weekly-ceiling and "
            "one-session-per-full-week rules")
    chosen, cost, time_s = best
    return SearchResult(
        qualified=best_key[0] == 0,
        predicted_seconds=time_s,
        total_cost=cost,
        schedule=tuple(problem.workouts[c].id for c in chosen),
        meta=SearchMeta(mode="brute_force", eps=None, layers=d_total, max_labels=evaluated,
                        labels_per_layer=(), runtime_s=time.perf_counter() - t0))
