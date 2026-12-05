import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any, Literal

import numpy as np

from optimiser.search.labels import Candidate, final_pick, prune_eps, prune_exact
from optimiser.search.problem import (
    Keep, NoFeasibleSchedule, SearchMeta, SearchProblem, SearchResult, check_state_free_rules, empty_layer_message,
    monday_of, needed_week_units, rule_text)

_STAGES = ("session_cap", "ceiling", "week_cap", "model")     # the per-workout checks of spec §7.2, in order


def solve(problem: SearchProblem,
          mode: Literal["exact", "eps"] = "exact",
          eps: Any = None,
          progress: Callable[[int, int], None] | None = None,
          keep: Keep = "cheapest") -> SearchResult:
    """Layered DP over the days of the block (spec §7.1–7.5, §7.7)."""
    if mode == "eps":
        if eps is None:
            raise ValueError("eps mode needs an eps value")
    elif mode == "exact":
        if eps is not None:
            raise ValueError("exact mode takes no eps value")
    else:
        raise ValueError(f"mode must be 'exact' or 'eps', got {mode!r}")

    if keep not in ("cheapest", "fittest"):
        raise ValueError(f"keep must be 'cheapest' or 'fittest', got {keep!r}")
    if mode == "exact" and keep != "cheapest":
        raise ValueError("exact mode takes no keep rule")

    t0 = time.perf_counter()
    check_state_free_rules(problem)
    model = problem.model
    d_total = problem.num_days
    ceiling = problem.ceiling_units
    units = [w.duration_min // 15 for w in problem.workouts]
    needs = needed_week_units(problem)

    layer: list[Candidate] = [Candidate(problem.initial_state, 0, 0.0, 0, 0)]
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
        too_long = [session_caps is not None and session_caps.get(w.sport) is not None
                    and w.duration_min > session_caps[w.sport] for w in problem.workouts]
        passed = [0] * len(_STAGES)
        cands: list[Candidate] = []
        for i, label in enumerate(layer):
            chronic = None
            for c, w in enumerate(problem.workouts):
                if too_long[c]:                                     # 1. late long-session cap
                    continue
                passed[0] += 1
                week_units = label.week_units + units[c]
                if week_units > ceiling:                            # 2. weekly ceiling
                    continue
                passed[1] += 1
                if fraction is not None and units[c] > 0:           # 3. week cap, from the state before the step
                    if chronic is None:                             # (never below the week's minimum or cap floor)
                        chronic = model.chronic_weekly_minutes(label.state)
                    if not week_units * 15 <= max(fraction * chronic, floor):
                        week_capped = True
                        continue
                passed[2] += 1
                r = model.step(label.state, day, w)                 # 4. the model
                if not r.feasible:
                    continue
                passed[3] += 1
                cands.append(Candidate(r.next_state, week_units, label.cost + r.cost, i, c))
        cause = next((rule for rule, n in zip(_STAGES, passed) if n == 0), None)

        if need > 0 and cands:                                  # 5. the week's minimum still within reach
            cands = [c for c in cands if c.week_units >= need]  # (on the day that closes the week: reached)
            if not cands:
                cause = "minimum"
        if day.weekday() == 6:                                  # 6. a Sunday closes the week (spec §7.2 step 6)
            if d >= 6 and cands:                                # its Monday is a slot, so the week is full
                cands = [c for c in cands if c.week_units > 0]
                if not cands:
                    cause = "one_session"
            cands = [c._replace(week_units=0) for c in cands]

        layer = prune_exact(cands, model) if mode == "exact" else prune_eps(cands, model, eps, keep)
        if not layer:
            first_week = monday_of(day) <= problem.start_date
            raise NoFeasibleSchedule(empty_layer_message(
                rule_text(problem, cause, day, week_capped), day, mode == "eps", cause,
                first_week=first_week), cause, first_week)

        parents.append(np.fromiter((c.parent for c in layer), dtype=np.uint32, count=len(layer)))
        codes.append(np.fromiter((c.code for c in layer), dtype=np.uint8, count=len(layer)))
        sizes.append(len(layer))
        if progress is not None:
            progress(d + 1, d_total)

    times = [model.race_performance(model.overnight(label.state), problem.event, problem.stratum)
             for label in layer]
    best, qualified = final_pick(times, [label.cost for label in layer], problem.goal_seconds,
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
        total_cost=layer[best].cost,
        schedule=tuple(problem.workouts[c].id for c in chosen),
        meta=SearchMeta(mode=mode, eps=repr(eps) if mode == "eps" else None, layers=d_total,
                        max_labels=max(sizes), labels_per_layer=tuple(sizes),
                        runtime_s=time.perf_counter() - t0,
                        keep=keep if mode == "eps" else None))
