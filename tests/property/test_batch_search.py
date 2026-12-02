import pytest
from datetime import date, timedelta
from hypothesis import given, settings, strategies as st
from checks import simulate
from optimiser.search.batch import solve_batch
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule, SearchProblem
from physio_fixtures import PINNED, marathon_model, physio_inputs, tri_model
from toy_fixtures import tiny_problem

TRI_WORKOUTS = physio_inputs().workouts
MAR_WORKOUTS = physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000).workouts
POWER = tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "power"})

@st.composite
def problems(draw):
    """Medium problems: big enough for boxes to merge labels, small enough for the reference search."""
    name = draw(st.sampled_from(["tri", "tri", "power", "marathon"]))
    model = {"tri": tri_model(), "power": POWER, "marathon": marathon_model()}[name]
    pool = MAR_WORKOUTS if name == "marathon" else TRI_WORKOUTS
    k = draw(st.integers(3, 7))
    chosen = (pool[0],) + tuple(draw(st.permutations(pool[1:]))[: k - 1])           # rest + k−1 others
    caps = [PINNED["fatigue_cap"][c] for c in model.components]
    if draw(st.booleans()):
        state = model.initial_state()
    else:
        state = tuple([draw(st.floats(0, 1.5)) for _ in model.sports] + [draw(st.floats(0, c)) for c in caps])
    start = date(2027, 1, 1) + timedelta(days=draw(st.integers(0, 364)))
    return (SearchProblem(model=model, workouts=chosen, start_date=start, num_days=draw(st.integers(1, 12)),
                          ceiling_minutes=draw(st.integers(0, 600)),
                          goal_seconds=model.race_performance(state) + draw(st.integers(-600, 300)),
                          initial_state=state),
            model.default_eps(draw(st.sampled_from([1.0, 2.0, 4.0]))))

def outcome(r):
    return (r.qualified, r.schedule, r.meta.labels_per_layer, r.meta.max_labels, r.meta.layers, r.meta.mode)

@settings(max_examples=120, deadline=None)
@given(problems())
def test_batch_search_reproduces_the_reference_search(case):
    problem, eps = case
    try:
        ref = solve(problem, "eps", eps)
    except NoFeasibleSchedule:
        with pytest.raises(NoFeasibleSchedule, match="exact mode"):
            solve_batch(problem, eps)
        return
    got = solve_batch(problem, eps)
    assert outcome(got) == outcome(ref)                              # same schedule, same labels in every layer
    assert got.total_cost == pytest.approx(ref.total_cost, rel=1e-9, abs=1e-12)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, rel=1e-12)
    assert got.meta.eps == ref.meta.eps
    assert simulate(problem, got.schedule) == pytest.approx((got.total_cost, got.predicted_seconds), rel=1e-9, abs=1e-9)

def week_problem(ceiling, days=7):
    by_id = {w.id: w for w in TRI_WORKOUTS}
    workouts = tuple(by_id[i] for i in ("rest", "bike_easy_60", "run_easy_45"))
    m = tri_model()
    return SearchProblem(model=m, workouts=workouts, start_date=date(2027, 1, 4), num_days=days,
                         ceiling_minutes=ceiling, goal_seconds=19000, initial_state=m.initial_state())

def test_full_week_forces_a_session_and_matches_the_reference():
    p, eps = week_problem(600), tri_model().default_eps()
    got, ref = solve_batch(p, eps), solve(p, "eps", eps)
    assert outcome(got) == outcome(ref) and sum(w != "rest" for w in got.schedule) >= 1

def test_no_feasible_schedule_names_exact_mode():
    with pytest.raises(NoFeasibleSchedule, match="exact mode"):
        solve_batch(week_problem(10), tri_model().default_eps())

def test_progress_and_meta():
    seen = []
    p, eps = week_problem(600, days=3), tri_model().default_eps(2.0)
    r = solve_batch(p, eps, progress=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]
    assert (r.meta.mode, r.meta.eps, r.meta.layers) == ("eps", repr(eps), 3)
    assert len(r.meta.labels_per_layer) == 3 and r.meta.max_labels == max(r.meta.labels_per_layer) and r.meta.runtime_s >= 0

def test_same_input_gives_the_same_schedule():
    p, eps = week_problem(600, days=10), tri_model().default_eps()
    assert solve_batch(p, eps).schedule == solve_batch(p, eps).schedule

def test_a_model_without_batch_methods_is_refused():
    with pytest.raises(TypeError, match="batch"):
        solve_batch(tiny_problem(990), object())

def test_eps_is_required():
    with pytest.raises(ValueError):
        solve_batch(week_problem(600, days=2), None)
