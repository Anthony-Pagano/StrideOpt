from datetime import date, timedelta

from hypothesis import strategies as st
from hypothesis.strategies import SearchStrategy

import dataclasses

from optimiser.model.toy import ToyModel, ToyState, ToyWorkout
from optimiser.search.problem import SearchProblem, WeekRules


@st.composite
def toy_models(draw) -> ToyModel:
    fatigue_cap = draw(st.integers(4, 15))
    fitness_cap = draw(st.integers(5, 30))
    return ToyModel(
        fitness_decay=draw(st.integers(0, 3)),
        fatigue_decay=draw(st.integers(0, 4)),
        fatigue_cap=fatigue_cap,
        fitness_cap=fitness_cap,
        base_time_s=1000,
        seconds_per_fitness=draw(st.integers(1, 20)),
        race_fatigue_penalty_s=draw(st.integers(0, 10)),
        initial_fitness=draw(st.integers(0, fitness_cap)),
        initial_fatigue=draw(st.integers(0, fatigue_cap)),
    )


@st.composite
def toy_workouts(draw, max_k: int) -> tuple[ToyWorkout, ...]:
    k = draw(st.integers(1, max_k))
    with_rest = draw(st.booleans())
    workouts = []
    for i in range(k):
        if i == 0 and with_rest:
            workouts.append(ToyWorkout("w0", 0, 0, 0))
        else:
            workouts.append(ToyWorkout(
                f"w{i}",
                draw(st.integers(1, 8)) * 15,
                draw(st.integers(0, 5)),
                draw(st.integers(0, 8))))
    return tuple(workouts)


@st.composite
def toy_problems(draw, max_days: int, max_k: int) -> SearchProblem:
    model = draw(toy_models())
    workouts = draw(toy_workouts(max_k))
    start = date(2026, 1, 1) + timedelta(days=draw(st.integers(0, 364)))
    return SearchProblem(
        model=model,
        workouts=workouts,
        start_date=start,
        num_days=draw(st.integers(1, max_days)),
        ceiling_minutes=draw(st.integers(0, 300)),
        goal_seconds=1000 + draw(st.integers(-60, 20)),
        initial_state=model.initial_state(None, None),
    )


@st.composite
def dominating_toy_pairs(draw, model: ToyModel) -> tuple[ToyState, ToyState]:
    """(a, b) with a dominating b, by construction."""
    b_fit = draw(st.integers(0, int(model.fitness_cap)))
    b_fat = draw(st.integers(0, int(model.fatigue_cap)))
    a_fit = min(model.fitness_cap, b_fit + draw(st.integers(0, 30)))
    a_fat = max(0, b_fat - draw(st.integers(0, 15)))
    return (a_fit, a_fat), (b_fit, b_fat)


@st.composite
def full_week_toy_problems(draw) -> SearchProblem:
    """Blocks that always contain at least one full Monday–Sunday week, so the session rule can decide."""
    model = draw(toy_models())
    start = date(2026, 1, 1) + timedelta(days=draw(st.integers(0, 364)))
    lead = (7 - start.weekday()) % 7            # days before the first Monday in the block
    num_days = lead + 7 + draw(st.integers(0, 2))
    k = 1 if num_days > 10 else draw(st.integers(1, 2))     # keeps the brute force under ~60k schedules
    workouts = [ToyWorkout("w0", 0, 0, 0)]
    for i in range(1, k + 1):
        workouts.append(ToyWorkout(
            f"w{i}",
            draw(st.integers(1, 8)) * 15,
            draw(st.integers(0, 5)),
            draw(st.integers(1, 8))))
    return SearchProblem(
        model=model,
        workouts=tuple(workouts),
        start_date=start,
        num_days=num_days,
        ceiling_minutes=draw(st.integers(0, 300)),
        goal_seconds=1000 + draw(st.integers(-60, 20)),
        initial_state=model.initial_state(None, None),
    )


@st.composite
def week_rules(draw, start: date, num_days: int, sports: tuple[str, ...], max_min_units: int,
               fractions: tuple[float, ...]) -> WeekRules:
    """Random week rules for a block: each slot may carry a week cap and session caps, each week a minimum
    and a cap floor."""
    mondays = sorted({start + timedelta(days=d) - timedelta(days=(start + timedelta(days=d)).weekday())
                      for d in range(num_days)})
    minimums = {m: draw(st.integers(0, max_min_units)) for m in mondays if draw(st.booleans())}
    # about one week in three carries a cap floor (decision TL-11), of up to two hours
    floors = {m: draw(st.integers(0, 8)) for m in mondays if draw(st.integers(0, 2)) == 0}
    # about one slot in three carries a week cap, and one in three session caps
    cap_fraction = tuple(draw(st.sampled_from((None, None) + fractions)) if draw(st.booleans()) else None
                         for _ in range(num_days))
    session_caps = tuple(
        draw(st.dictionaries(st.sampled_from(sports), st.integers(0, 8).map(lambda u: u * 15), min_size=1))
        if draw(st.integers(0, 2)) == 0 else None
        for _ in range(num_days))
    return WeekRules(min_week_units=minimums, week_cap_fraction=cap_fraction,
                     session_cap_minutes=session_caps,
                     pick_tolerance=draw(st.sampled_from([0.0, 0.0, 0.005, 0.01, 0.05])),
                     week_cap_floor_units=floors)


@st.composite
def toy_problems_with_rules(draw, max_days: int, max_k: int) -> SearchProblem:
    """`toy_problems` with random week rules, tight enough to decide: minimums up to 2 h (never above the
    ceiling, as the caller caps them), week caps from a fifth to one and a half times the chronic minutes
    (15 per unit of toy fitness), session caps of 0 to 2 h."""
    problem = draw(toy_problems(max_days, max_k))
    rules = draw(week_rules(problem.start_date, problem.num_days, ("toy",),
                            max_min_units=min(8, problem.ceiling_units), fractions=(0.2, 0.5, 0.8, 1.0, 1.5)))
    return dataclasses.replace(problem, rules=rules)


@st.composite
def full_week_toy_problems_with_rules(draw) -> SearchProblem:
    problem = draw(full_week_toy_problems())
    rules = draw(week_rules(problem.start_date, problem.num_days, ("toy",),
                            max_min_units=min(6, problem.ceiling_units), fractions=(0.2, 0.5, 0.8, 1.0, 1.5)))
    return dataclasses.replace(problem, rules=rules)


@st.composite
def unreachable_goal_toy_problems(draw) -> SearchProblem:
    """Toy problems with a goal no plan reaches and a pick tolerance up to 0.1, so the final pick within
    the tolerance of the fastest decides every draw that has a plan. Rest and two to four workouts over
    four to seven days give plans enough choice that the tolerance often changes the pick; half the
    draws carry random week rules too."""
    model = draw(toy_models())
    workouts = (ToyWorkout("rest", 0, 0, 0),) + tuple(
        ToyWorkout(f"w{i}", draw(st.integers(1, 6)) * 15, draw(st.integers(1, 5)), draw(st.integers(1, 6)))
        for i in range(1, draw(st.integers(3, 5))))
    num_days = draw(st.integers(4, 7))
    start = date(2026, 1, 1) + timedelta(days=draw(st.integers(0, 364)))
    tolerance = draw(st.sampled_from([0.0, 0.01, 0.02, 0.05, 0.1]) | st.floats(0.0, 0.1))
    if draw(st.booleans()):
        rules = draw(week_rules(start, num_days, ("toy",), max_min_units=4, fractions=(0.5, 0.8, 1.0, 1.5)))
    else:
        rules = WeekRules(min_week_units={}, week_cap_fraction=(None,) * num_days,
                          session_cap_minutes=(None,) * num_days, pick_tolerance=0.0)
    return SearchProblem(model=model, workouts=workouts, start_date=start, num_days=num_days,
                         ceiling_minutes=draw(st.integers(120, 300)), goal_seconds=0,
                         initial_state=model.initial_state(None, None),
                         rules=dataclasses.replace(rules, pick_tolerance=tolerance))
