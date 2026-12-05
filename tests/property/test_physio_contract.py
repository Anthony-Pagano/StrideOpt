import dataclasses
import functools
import pytest
from datetime import date, timedelta
from hypothesis import given, settings, strategies as st
from checks import simulate
from strategies import week_rules
from contract import check_markov, check_monotone, check_non_negative_cost, check_reflexive
from optimiser.search.brute_force import brute_force
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule, SearchProblem
from optimiser.model.physio_v1 import PhysioModelV1
from physio_fixtures import PINNED, marathon_model, physio_config, physio_inputs, reported_model, tri_model

DAY = date(2027, 1, 4)
MODELS = {
    "exponential": tri_model,
    "power": lambda: tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "power"}),
    "logistic": lambda: tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "logistic"}),
    "marathon": marathon_model,
    "reported": reported_model,         # no bike benchmark, 0 recent bike and run hours: floor, carry-over, wide boxes
}


@functools.cache
def model_named(name):
    return MODELS[name]()


TRI_WORKOUTS = physio_inputs().workouts
MARATHON_WORKOUTS = physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000).workouts
POOL = ("bike_easy_60", "run_easy_45", "bike_threshold_60", "swim_easy_30", "run_tempo_45", "brick_60")


@st.composite
def states(draw, model):
    kind = draw(st.sampled_from(["normal", "normal", "near_caps", "very_fit"]))
    top, floor = {"normal": (1.5, 0.0), "near_caps": (1.0, 0.97), "very_fit": (3.0, 0.0)}[kind]
    fitness = tuple(draw(st.floats(0, top)) for _ in model.sports)
    fatigue = tuple(draw(st.floats(floor * PINNED["fatigue_cap"][c], PINNED["fatigue_cap"][c]))
                    for c in model.components)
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
    if draw(st.integers(0, 2)) == 0:      # a full Monday-Sunday week: one session is forced
        start = DAY + timedelta(days=7 * draw(st.integers(0, 51)))
        num_days = 7
        ids = [draw(st.sampled_from(POOL))]
    else:
        start = date.fromordinal(date(2027, 1, 1).toordinal() + draw(st.integers(0, 364)))
        num_days = draw(st.integers(1, 5))
        k = draw(st.integers(2, 3))
        ids = draw(st.lists(st.sampled_from(POOL), min_size=k, max_size=k, unique=True))
    initial = model.initial_state() if draw(st.integers(0, 3)) == 0 else draw(states(model))
    return SearchProblem(
        model=model,
        workouts=tuple(by_id[i] for i in ("rest", *ids)),
        start_date=start,
        num_days=num_days,
        ceiling_minutes=draw(st.integers(0, 600)),
        goal_seconds=19600 + draw(st.integers(-300, 300)),
        initial_state=initial,
    )


@pytest.mark.parametrize("name", list(MODELS))
@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_physio_model_satisfies_the_contract(name, data):
    model = model_named(name)
    a, b = data.draw(dominating_pairs(model))
    workouts = TRI_WORKOUTS if name != "marathon" else MARATHON_WORKOUTS
    w = data.draw(st.sampled_from(workouts))
    for state in (a, b):
        check_markov(model, state, DAY, w)
        check_non_negative_cost(model, state, DAY, w)
        check_reflexive(model, state)
    check_monotone(model, a, b, DAY, w)


@pytest.mark.parametrize("scale", [0.5, 1.0, 2.0])
def test_boxes_do_not_depend_on_block_length(scale):                      # P4
    reference = tri_model().default_eps(scale)
    for start, race in (("2027-04-18", "2027-04-25"), ("2026-11-01", "2027-04-25"), ("2027-01-04", "2027-01-05")):
        other = PhysioModelV1(physio_inputs(block_start_date=start, race_date=race), physio_config())
        assert other.default_eps(scale) == reference


@settings(max_examples=200, deadline=None)
@given(data=st.data())
def test_box_keys_stay_inside_the_fixed_range(data):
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


@pytest.mark.parametrize("name", ["exponential", "power", "reported"])
@settings(max_examples=40, deadline=None)
@given(data=st.data())
def test_exact_search_equals_brute_force_with_week_rules_and_the_real_model(name, data):
    # random minimums, week caps (a tenth to the whole of the chronic minutes), cap floors, session caps and pick
    # tolerances; one draw in two with a goal no plan reaches, so the final pick within the tolerance decides it
    model = model_named(name)
    problem = data.draw(small_problems(model))
    rules = data.draw(week_rules(problem.start_date, problem.num_days, ("swim", "bike", "run", "brick"),
                                 max_min_units=min(8, problem.ceiling_units), fractions=(0.1, 0.3, 0.5, 0.8, 1.0)))
    goal = 0 if data.draw(st.booleans()) else problem.goal_seconds
    agree(dataclasses.replace(problem, rules=rules, goal_seconds=goal), solve)


@settings(max_examples=40, deadline=None)
@given(data=st.data())
def test_very_fine_eps_reproduces_exact_with_the_real_model(data):
    model = tri_model()
    agree(data.draw(small_problems(model)), lambda p: solve(p, "eps", model.default_eps(0.001)))


def test_pinned_small_instance():
    # Monday 4 Jan 2027, 4 days, rest + three sessions. The example athlete trains below the 70.3 reference, so bike
    # fitness now also cuts the run's carry-over: one threshold ride beats resting throughout (was all rest, 19596.5068 s,
    # cost 0.44131; that schedule now predicts 19943.30 s)
    model = tri_model()
    by_id = {w.id: w for w in TRI_WORKOUTS}
    workouts = tuple(by_id[i] for i in ("rest", "bike_easy_60", "run_easy_45", "bike_threshold_60"))
    p = SearchProblem(model=model, workouts=workouts, start_date=DAY, num_days=4, ceiling_minutes=240,
                      goal_seconds=19000, initial_state=model.initial_state())
    r = solve(p)
    assert (r.qualified, r.schedule) == (False, ("bike_threshold_60",) + ("rest",) * 3)
    assert (r.predicted_seconds, r.total_cost) == pytest.approx((19934.6118, 0.606186), abs=1e-3)


def problem(ids, days, ceiling, state=None):
    model = tri_model()
    by_id = {w.id: w for w in TRI_WORKOUTS}
    return SearchProblem(model=model, workouts=tuple(by_id[i] for i in ids), start_date=DAY, num_days=days,
                         ceiling_minutes=ceiling, goal_seconds=19000,
                         initial_state=model.initial_state() if state is None else state)


def test_full_week_forces_one_session():
    p = problem(("rest", "bike_easy_60", "run_easy_45"), days=7, ceiling=600)
    # was one ride and six rest days (19573.4277 s, cost 0.671627; now 19950.43 s): with the example athlete below the
    # reference, bike fitness also cuts the run's carry-over, so more riding pays
    for run in (solve, brute_force):
        r = run(p)
        assert (r.qualified, r.schedule) == (False, ("bike_easy_60",) * 4 + ("rest",) * 3)
        assert (r.predicted_seconds, r.total_cost) == pytest.approx((19922.6576, 0.960457), abs=1e-3)


def test_full_week_with_no_room_for_a_session_is_infeasible():
    p = problem(("rest", "bike_easy_60", "run_easy_45"), days=7, ceiling=10)
    for run in (solve, brute_force):
        with pytest.raises(NoFeasibleSchedule):
            run(p)


def test_training_beats_resting_for_an_untrained_rested_athlete():
    p = problem(("rest", "bike_threshold_60", "run_tempo_45"), days=3, ceiling=600, state=(0.0,) * 6)
    for run in (solve, brute_force):
        r = run(p)
        # was two rides and a rest day (20599.8583 s, cost 0.048316; now 21540.42 s): the floor now sits at the
        # reference fitness, and bike fitness also cuts the run's carry-over
        assert r.schedule == ("bike_threshold_60",) * 3
        assert (r.predicted_seconds, r.total_cost) == pytest.approx((21493.1699, 0.076297), abs=1e-3)


def test_eps_mode_merges_labels_on_a_pinned_instance():
    model = tri_model()
    p = problem(("rest", "bike_threshold_60", "run_tempo_45"), days=3, ceiling=600, state=(0.0,) * 6)
    exact, eps = solve(p), solve(p, "eps", model.default_eps())
    assert exact.meta.labels_per_layer == (3, 9, 27) and eps.meta.max_labels < 27          # boxes merged labels
    assert 0 <= eps.predicted_seconds - exact.predicted_seconds < 60                        # one instance, not an accuracy claim: ε-mode was 15 s slower here before the starting-estimate change and now matches; see decision M3-16 for the measured gap
    assert simulate(p, eps.schedule) == pytest.approx((eps.total_cost, eps.predicted_seconds), abs=1e-6)
