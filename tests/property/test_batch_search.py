import dataclasses
import functools
import pytest
from datetime import date, timedelta
from hypothesis import given, settings, strategies as st
from checks import simulate
from optimiser.catalogue.schema import Workout
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.search.batch import check_parent_index, solve_batch
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule, SearchProblem
from strategies import week_rules
from physio_fixtures import PINNED, marathon_model, physio_config, physio_inputs, reported_inputs, reported_model, tri_model
from toy_fixtures import tiny_problem
from optimiser.model.toy import ToyEps

TRI_INPUTS = physio_inputs()
MAR_INPUTS = physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000)
TRI_WORKOUTS = TRI_INPUTS.workouts
MAR_WORKOUTS = MAR_INPUTS.workouts
POWER_CONFIG = {"diminishing_returns": PINNED["diminishing_returns"] | {"family": "power"}}
POWER = tri_model(**POWER_CONFIG)

def twin(workout, **changes):
    """The same workout under a new id: steps from equal states give exactly equal states and costs."""
    return workout.model_copy(update={"id": workout.id + "_twin"} | changes)

def short_twin(workout, minutes):
    """A valid twin that is shorter: same stimulus and fatigue load, one segment of `minutes`."""
    (segment,) = workout.segments
    return Workout.model_validate(workout.model_dump() | {
        "id": workout.id + "_twin", "total_duration_min": minutes,
        "segments": [segment.model_dump() | {"duration_s": minutes * 60}]})

def model_with(inputs, extra, **config):
    """A model whose catalogue also holds `extra`, so it can step them."""
    return PhysioModelV1(dataclasses.replace(inputs, workouts=inputs.workouts + tuple(extra)), physio_config(**config))

@functools.lru_cache(maxsize=None)
def twin_model(name):
    """The family's model, built from inputs that also hold a twin of every non-rest workout.

    A twin only adds an entry to the model's workout table (same stimulus, so the contract check is
    unchanged), so this model behaves exactly like the family's own; it is built once per family."""
    inputs = MAR_INPUTS if name == "marathon" else TRI_INPUTS
    return model_with(inputs, [twin(w) for w in inputs.workouts if w.sport != "rest"],
                      **(POWER_CONFIG if name == "power" else {}))

@st.composite
def problems(draw):
    """Medium problems: big enough for boxes to merge labels, small enough for the reference search."""
    name = draw(st.sampled_from(["tri", "tri", "power", "marathon"]))
    model = {"tri": tri_model(), "power": POWER, "marathon": marathon_model()}[name]
    pool = MAR_WORKOUTS if name == "marathon" else TRI_WORKOUTS
    k = draw(st.integers(3, 7))
    chosen = (pool[0],) + tuple(draw(st.permutations(pool[1:]))[: k - 1])           # rest + k−1 others
    if draw(st.integers(0, 2)) == 0:                     # one time in three a twin, so cost ties occur
        original = draw(st.sampled_from(chosen[1:]))
        # sometimes 15 minutes shorter: equal states then sit in different week groups, so a tie can
        # cross parents and only the generation order decides it (see the cross-parent test below)
        shorter = len(original.segments) == 1 and original.total_duration_min >= 30 and draw(st.booleans())
        chosen += (short_twin(original, original.total_duration_min - 15) if shorter else twin(original),)
        model = twin_model(name)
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

@pytest.mark.parametrize("keep", ["cheapest", "fittest"])
@settings(max_examples=120, deadline=None)
@given(problems())
def test_batch_search_reproduces_the_reference_search(keep, case):
    problem, eps = case
    try:
        ref = solve(problem, "eps", eps, keep=keep)
    except NoFeasibleSchedule as exc:
        with pytest.raises(NoFeasibleSchedule) as raised:
            solve_batch(problem, eps, keep=keep)
        assert str(raised.value) == str(exc)                            # the same rule, the same day
        return
    got = solve_batch(problem, eps, keep=keep)
    assert outcome(got) == outcome(ref)                              # same schedule, same labels in every layer
    assert got.total_cost == pytest.approx(ref.total_cost, rel=1e-9, abs=1e-12)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, rel=1e-12)
    assert got.meta.eps == ref.meta.eps
    assert simulate(problem, got.schedule) == pytest.approx((got.total_cost, got.predicted_seconds), rel=1e-9, abs=1e-9)

@st.composite
def problems_with_rules(draw):
    """`problems()` with random week rules: week caps from a tenth to the whole of the chronic minutes, session
    caps per sport, minimums up to 4 h (never above the ceiling) and a pick tolerance."""
    problem, eps = draw(problems())
    rules = draw(week_rules(problem.start_date, problem.num_days, ("swim", "bike", "run", "brick"),
                            max_min_units=min(16, problem.ceiling_units), fractions=(0.1, 0.3, 0.5, 0.8, 1.0)))
    return dataclasses.replace(problem, rules=rules), eps

@pytest.mark.parametrize("keep", ["cheapest", "fittest"])
@settings(max_examples=120, deadline=None)
@given(problems_with_rules())
def test_batch_search_reproduces_the_reference_search_with_week_rules(keep, case):
    problem, eps = case
    try:
        ref = solve(problem, "eps", eps, keep=keep)
    except NoFeasibleSchedule as exc:
        with pytest.raises(NoFeasibleSchedule) as raised:
            solve_batch(problem, eps, keep=keep)
        assert str(raised.value) == str(exc)                            # the same rule, the same day
        return
    got = solve_batch(problem, eps, keep=keep)
    assert outcome(got) == outcome(ref)
    assert got.total_cost == pytest.approx(ref.total_cost, rel=1e-9, abs=1e-12)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, rel=1e-12)
    assert simulate(problem, got.schedule) == pytest.approx((got.total_cost, got.predicted_seconds), rel=1e-9, abs=1e-9)

@pytest.mark.parametrize("keep", ["cheapest", "fittest"])
@pytest.mark.parametrize("scale", [2.0, 4.0])          # 4 is the API's default; 1.0 takes about 8 s
def test_batch_search_reproduces_the_reference_search_for_an_untrained_athlete(scale, keep):      # Review Focus 5
    # the reported profile (no bike benchmark, 0 recent bike and run hours: much wider box ranges), cut to 10 days
    inputs, model = reported_inputs(), reported_model()
    p = SearchProblem(model=model, workouts=inputs.workouts, start_date=inputs.profile.block_start_date, num_days=10,
                      ceiling_minutes=inputs.profile.ceiling_minutes, goal_seconds=inputs.profile.goal_time_seconds,
                      initial_state=model.initial_state())
    eps = model.default_eps(scale)
    got, ref = solve_batch(p, eps, keep=keep), solve(p, "eps", eps, keep=keep)
    assert got.meta.labels_per_layer == ref.meta.labels_per_layer and got.schedule == ref.schedule
    assert outcome(got) == outcome(ref)
    assert got.total_cost == pytest.approx(ref.total_cost, rel=1e-9, abs=1e-12)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, rel=1e-12)
    assert any(w != "rest" for w in got.schedule)                          # a full week forces at least one session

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

def test_no_feasible_schedule_in_the_first_week_says_no_mode_helps():
    # the one-session rule in the block's first week: every mode has only the plan that rests from the start, so the
    # message does not suggest exact mode (final re-review N2), and it is the reference search's message
    p, eps = week_problem(10), tri_model().default_eps()
    with pytest.raises(NoFeasibleSchedule, match="no eps or mode changes it") as got:
        solve_batch(p, eps)
    with pytest.raises(NoFeasibleSchedule) as ref:
        solve(p, "eps", eps)
    assert "exact mode" not in str(got.value) and str(got.value) == str(ref.value)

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

def test_a_cost_tie_keeps_the_earliest_candidate():
    by_id = {w.id: w for w in TRI_WORKOUTS}
    rest, bike = by_id["rest"], by_id["bike_easy_60"]
    m = model_with(TRI_INPUTS, [twin(bike)])
    eps = m.default_eps()

    def problem(*workouts):                                       # a full week forces a session
        return SearchProblem(model=m, workouts=workouts, start_date=date(2027, 1, 4), num_days=7,
                             ceiling_minutes=600, goal_seconds=19000, initial_state=m.initial_state())

    first, swapped = problem(rest, bike, twin(bike)), problem(rest, twin(bike), bike)
    for p in (first, swapped):
        assert outcome(solve_batch(p, eps)) == outcome(solve(p, "eps", eps))
    # the reference itself picks whichever twin is listed first: the tie rule decided the schedule
    ref_first, ref_swapped = solve(first, "eps", eps).schedule, solve(swapped, "eps", eps).schedule
    assert "bike_easy_60" in ref_first and "bike_easy_60_twin" not in ref_first
    assert "bike_easy_60_twin" in ref_swapped and "bike_easy_60" not in ref_swapped

def test_a_cross_parent_tie_follows_generation_order():
    """Saturday's bike (60 min) and its 45-min twin give equal states in different week groups; on
    Sunday the 30-min run twin fits only after the bike, the 45-min run only after the bike twin, and
    the week reset merges the two into one group at equal cost. The earlier parent must win."""
    by_id = {w.id: w for w in TRI_WORKOUTS}
    bike, run = by_id["bike_easy_60"], by_id["run_easy_45"]
    bike_twin, run_twin = short_twin(bike, 45), short_twin(run, 30)
    m = model_with(TRI_INPUTS, [bike_twin, run_twin])
    eps = m.default_eps()
    p = SearchProblem(model=m, workouts=(by_id["rest"], bike, run, bike_twin, run_twin),
                      start_date=date(2027, 1, 8), num_days=9, ceiling_minutes=90, goal_seconds=19000,
                      initial_state=m.initial_state())
    ref = solve(p, "eps", eps)
    assert outcome(solve_batch(p, eps)) == outcome(ref)
    assert ref.schedule[1:3] == ("bike_easy_60", "run_easy_45_twin")
    other = ref.schedule[:1] + ("bike_easy_60_twin", "run_easy_45") + ref.schedule[3:]
    assert simulate(p, other) == simulate(p, ref.schedule)                       # an exact tie

def test_a_layer_too_large_for_a_uint32_parent_index_is_refused():
    check_parent_index(2**32)                                    # indices 0 .. 2**32 − 1 fit
    with pytest.raises(OverflowError, match="uint32"):
        check_parent_index(2**32 + 1)


def test_meta_records_the_keep_rule():
    p = tiny_problem(990)
    eps = ToyEps(2.0, 2.0)
    assert solve(p, "exact").meta.keep is None
    assert solve(p, "eps", eps).meta.keep == "cheapest"
    p = week_problem(600)
    eps = tri_model().default_eps()
    assert solve_batch(p, eps).meta.keep == "cheapest"
    assert solve_batch(p, eps, keep="fittest").meta.keep == "fittest"
