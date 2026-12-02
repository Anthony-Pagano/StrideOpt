import pytest
from datetime import date
from hypothesis import given, settings, strategies as st
from checks import simulate
from contract import check_markov, check_monotone, check_non_negative_cost, check_reflexive
from optimiser.search.brute_force import brute_force
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule, SearchProblem
from physio_fixtures import PINNED, marathon_model, physio_inputs, tri_model

DAY = date(2027, 1, 4)
MODELS = {
    "exponential": tri_model,
    "power": lambda: tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "power"}),
    "logistic": lambda: tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "logistic"}),
    "marathon": marathon_model,
}
TRI_WORKOUTS = physio_inputs().workouts
MARATHON_WORKOUTS = physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000).workouts
POOL = ("bike_easy_60", "run_easy_45", "bike_threshold_60", "swim_easy_30", "run_tempo_45", "brick_60")


@st.composite
def states(draw, model):
    fitness = tuple(draw(st.floats(0, 1.5)) for _ in model.sports)
    fatigue = tuple(draw(st.floats(0, PINNED["fatigue_cap"][c])) for c in model.components)
    return fitness + fatigue


@st.composite
def dominating_pairs(draw, model):
    """(a, b) with a dominating b. Each difference is exactly zero or well above rounding error."""
    b = draw(states(model))
    n = len(model.sports)
    gain = st.one_of(st.just(0.0), st.floats(1e-6, 0.5))
    shrink = st.one_of(st.just(1.0), st.floats(0, 0.999999))
    a = (tuple(f + draw(gain) for f in b[:n]) + tuple(x * draw(shrink) for x in b[n:]))
    return a, b


@st.composite
def small_problems(draw, model):
    by_id = {w.id: w for w in TRI_WORKOUTS}
    k = draw(st.integers(2, 3))
    ids = draw(st.lists(st.sampled_from(POOL), min_size=k, max_size=k, unique=True))
    start = date(2027, 1, 1).toordinal() + draw(st.integers(0, 364))
    return SearchProblem(
        model=model,
        workouts=tuple(by_id[i] for i in ("rest", *ids)),
        start_date=date.fromordinal(start),
        num_days=draw(st.integers(1, 5)),
        ceiling_minutes=draw(st.integers(0, 600)),
        goal_seconds=19600 + draw(st.integers(-300, 300)),
        initial_state=model.initial_state(),
    )


@pytest.mark.parametrize("name", list(MODELS))
@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_physio_model_satisfies_the_contract(name, data):
    model = MODELS[name]()
    a, b = data.draw(dominating_pairs(model))
    workouts = TRI_WORKOUTS if name != "marathon" else MARATHON_WORKOUTS
    w = data.draw(st.sampled_from(workouts))
    for state in (a, b):
        check_markov(model, state, DAY, w)
        check_non_negative_cost(model, state, DAY, w)
        check_reflexive(model, state)
    check_monotone(model, a, b, DAY, w)


@settings(max_examples=200, deadline=None)
@given(data=st.data())
def test_box_keys_stay_in_a_fixed_range(data):                            # P4
    model = tri_model()
    eps = model.default_eps(data.draw(st.sampled_from([0.5, 1.0, 2.0])))
    state = tuple(data.draw(st.floats(0, 1e6)) for _ in range(6))
    key = model.box_key(state, eps)
    for k, (lo, hi, width) in zip(key[:3], eps.fitness):
        assert 0 <= k <= (hi - lo) // width
    for k, (_, boxes) in zip(key[3:], eps.fatigue):
        assert 0 <= k <= boxes - 1


def agree(problem, run):
    try:
        ref = brute_force(problem)
    except NoFeasibleSchedule:
        with pytest.raises(NoFeasibleSchedule):
            run(problem)
        return
    got = run(problem)
    assert got.qualified == ref.qualified
    assert got.total_cost == pytest.approx(ref.total_cost, abs=1e-9)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, abs=1e-6)
    assert simulate(problem, got.schedule) == pytest.approx((got.total_cost, got.predicted_seconds), abs=1e-6)


@settings(max_examples=60, deadline=None)
@given(data=st.data())
def test_exact_search_equals_brute_force_with_the_real_model(data):
    agree(data.draw(small_problems(tri_model())), solve)


@settings(max_examples=40, deadline=None)
@given(data=st.data())
def test_very_fine_eps_reproduces_exact_with_the_real_model(data):
    model = tri_model()
    agree(data.draw(small_problems(model)), lambda p: solve(p, "eps", model.default_eps(0.001)))


def test_pinned_small_instance():
    # Monday 4 Jan 2027, 4 days, rest + three sessions: nothing beats resting before the race
    model = tri_model()
    by_id = {w.id: w for w in TRI_WORKOUTS}
    workouts = tuple(by_id[i] for i in ("rest", "bike_easy_60", "run_easy_45", "bike_threshold_60"))
    p = SearchProblem(model=model, workouts=workouts, start_date=DAY, num_days=4, ceiling_minutes=240,
                      goal_seconds=19000, initial_state=model.initial_state())
    r = solve(p)
    assert (r.qualified, r.schedule) == (False, ("rest",) * 4)
    assert (r.predicted_seconds, r.total_cost) == pytest.approx((19596.5068, 0.44131), abs=1e-3)
