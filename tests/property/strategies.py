from datetime import date, timedelta

from hypothesis import strategies as st
from hypothesis.strategies import SearchStrategy

from optimiser.model.toy import ToyModel, ToyState, ToyWorkout
from optimiser.search.problem import SearchProblem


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
