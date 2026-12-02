"""Independent re-implementation of the plan rules, used to audit search results."""
from datetime import timedelta


def simulate(problem, schedule) -> tuple[float, float]:
    """Replay schedule; return (total_cost, predicted_seconds). AssertionError if any rule is broken."""
    assert len(schedule) == problem.num_days, "schedule length != num_days"
    model = problem.model
    by_id = {w.id: w for w in problem.workouts}
    state = problem.initial_state
    total = 0.0
    weeks: dict[tuple[int, int], list[int]] = {}      # iso (year, week) -> [minutes, slots]
    for d, wid in enumerate(schedule):
        day = problem.start_date + timedelta(days=d)
        w = by_id[wid]
        r = model.step(state, day, w)
        assert r.feasible, f"infeasible step on {day} with {wid}"
        state = r.next_state
        total += r.cost
        entry = weeks.setdefault(day.isocalendar()[:2], [0, 0])
        entry[0] += w.duration_min
        entry[1] += 1
    limit = (problem.ceiling_minutes // 15) * 15
    for week, (minutes, slots) in weeks.items():
        assert minutes <= limit, f"week {week} has {minutes} min over ceiling {limit}"
        if slots == 7:
            assert minutes > 0, f"full week {week} has no session"
    seconds = model.race_performance(model.overnight(state), problem.event, problem.stratum)
    return total, seconds
