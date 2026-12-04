"""Independent re-implementation of the plan rules, used to audit search results."""
from datetime import timedelta


def simulate(problem, schedule) -> tuple[float, float]:
    """Replay schedule; return (total_cost, predicted_seconds). AssertionError if any rule is broken."""
    assert len(schedule) == problem.num_days, "schedule length != num_days"
    model = problem.model
    rules = problem.rules
    by_id = {w.id: w for w in problem.workouts}
    state = problem.initial_state
    total = 0.0
    weeks: dict = {}      # Monday -> [minutes, slots]
    for d, wid in enumerate(schedule):
        day = problem.start_date + timedelta(days=d)
        w = by_id[wid]
        entry = weeks.setdefault(day - timedelta(days=day.weekday()), [0, 0])
        if rules is not None:
            caps = rules.session_cap_minutes[d]
            if caps is not None and w.sport in caps:
                assert w.duration_min <= caps[w.sport], f"{wid} on {day} is over the session cap"
            f = rules.week_cap_fraction[d]
            if f is not None and w.duration_min > 0:
                monday = day - timedelta(days=day.weekday())
                least = max(rules.min_week_units.get(monday, 0), rules.week_cap_floor_units.get(monday, 0)) * 15
                assert entry[0] + w.duration_min <= max(f * model.chronic_weekly_minutes(state), least), \
                    f"{wid} on {day} takes the week over the week cap"
        r = model.step(state, day, w)
        assert r.feasible, f"infeasible step on {day} with {wid}"
        state = r.next_state
        total += r.cost
        entry[0] += w.duration_min
        entry[1] += 1
    limit = (problem.ceiling_minutes // 15) * 15
    for monday, (minutes, slots) in weeks.items():
        assert minutes <= limit, f"week of {monday} has {minutes} min over ceiling {limit}"
        if slots == 7:
            assert minutes > 0, f"full week of {monday} has no session"
        if rules is not None:
            least = rules.min_week_units.get(monday, 0) * 15
            assert minutes >= least, f"week of {monday} has {minutes} min, under its minimum {least}"
    seconds = model.race_performance(model.overnight(state), problem.event, problem.stratum)
    return total, seconds
