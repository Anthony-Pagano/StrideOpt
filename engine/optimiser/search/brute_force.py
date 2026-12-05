import time
from datetime import timedelta

from optimiser.search.problem import (
    NoFeasibleSchedule, SearchMeta, SearchProblem, SearchResult, monday_of, rule_text)


def brute_force(problem: SearchProblem, max_schedules: int = 10_000_000) -> SearchResult:
    """Exhaustive reference search (the oracle for the DP search, spec §7.8)."""
    t0 = time.perf_counter()
    k = len(problem.workouts)
    d_total = problem.num_days
    if k ** d_total > max_schedules:
        raise ValueError(
            f"{k}**{d_total} schedules exceeds max_schedules={max_schedules}")

    # Week group of each slot, from the ISO (year, week) of its date.
    days = [problem.start_date + timedelta(days=d) for d in range(d_total)]
    keys = [day.isocalendar()[:2] for day in days]
    group_of: list[int] = []
    group_keys: list[tuple[int, int]] = []
    group_last_day = []                 # the slot that closes each week (its Sunday or the block's last day)
    for day, key in zip(days, keys):
        if not group_keys or group_keys[-1] != key:
            group_keys.append(key)
            group_last_day.append(day)
        group_of.append(len(group_keys) - 1)
        group_last_day[-1] = day
    slots_in_group = [group_of.count(g) for g in range(len(group_keys))]
    ceiling = problem.ceiling_units * 15

    rules = problem.rules
    minimum = [rules.min_week_units.get(monday_of(day), 0) * 15 if rules else 0 for day in group_last_day]
    cap_floor = [rules.cap_floor_minutes(monday_of(day)) if rules else 0.0 for day in group_last_day]
    fraction = [rules.week_cap_fraction[d] if rules else None for d in range(d_total)]
    session_caps = [rules.session_cap_minutes[d] if rules else None for d in range(d_total)]
    tolerance = rules.pick_tolerance if rules else 0.0

    model = problem.model
    durations = [w.duration_min for w in problem.workouts]
    broken: set[tuple] = set()          # (rule, day) of every rule that refused some schedule (for the message)
    best_qualifying: tuple | None = None        # (cost, time, codes)
    fastest = float("inf")
    near: list[tuple] = []                      # non-qualifying (cost, time, order, codes) within tolerance
    evaluated = 0
    codes: list[int] = []
    week_minutes = [0] * len(group_keys)        # running minutes of each week along the current branch

    def finish(state, cost: float) -> None:
        nonlocal best_qualifying, fastest, near, evaluated
        for g, m in enumerate(week_minutes):
            day = group_last_day[g]
            if m > ceiling:
                broken.add(("ceiling", day))
                return
            if m < minimum[g]:
                broken.add(("minimum", day))
                return
            if slots_in_group[g] == 7 and m == 0:
                broken.add(("one_session", day))
                return
        evaluated += 1
        time_s = model.race_performance(model.overnight(state), problem.event, problem.stratum)
        if time_s <= problem.goal_seconds:
            if best_qualifying is None or (cost, time_s) < best_qualifying[:2]:
                best_qualifying = (cost, time_s, tuple(codes))
        elif best_qualifying is None:
            if time_s < fastest:
                fastest = time_s
                near = [n for n in near if n[1] <= fastest * (1.0 + tolerance)]
            if time_s <= fastest * (1.0 + tolerance):
                near.append((cost, time_s, evaluated, tuple(codes)))

    def dfs(d: int, state, cost: float) -> None:
        if d == d_total:
            finish(state, cost)
            return
        day = days[d]
        g = group_of[d]
        caps = session_caps[d]
        chronic = None
        for c, w in enumerate(problem.workouts):
            if caps is not None and caps.get(w.sport) is not None and w.duration_min > caps[w.sport]:
                broken.add(("session_cap", day))
                continue
            total = week_minutes[g] + durations[c]
            if fraction[d] is not None and durations[c] > 0:
                if chronic is None:
                    chronic = model.chronic_weekly_minutes(state)
                if not total <= max(fraction[d] * chronic, cap_floor[g]):    # never below the minimum or floor
                    broken.add(("week_cap", day))
                    continue
            step = model.step(state, day, w)
            if not step.feasible:
                broken.add(("model", day))
                continue
            codes.append(c)
            week_minutes[g] = total
            dfs(d + 1, step.next_state, cost + step.cost)
            week_minutes[g] -= durations[c]
            codes.pop()

    dfs(0, problem.initial_state, 0.0)

    if best_qualifying is not None:
        cost, time_s, chosen = best_qualifying
    elif near:
        cost, time_s, _, chosen = min(near)
    else:
        raise NoFeasibleSchedule(
            "no schedule satisfies the plan rules; every schedule breaks at least one of: "
            + "; ".join(sorted({rule_text(problem, rule, day) for rule, day in broken})))
    return SearchResult(
        qualified=best_qualifying is not None,
        predicted_seconds=time_s,
        total_cost=cost,
        schedule=tuple(problem.workouts[c].id for c in chosen),
        meta=SearchMeta(mode="brute_force", eps=None, layers=d_total, max_labels=evaluated,
                        labels_per_layer=(), runtime_s=time.perf_counter() - t0))
