import numpy as np, pytest
from datetime import date
from hypothesis import given, settings, strategies as st
from optimiser.catalogue.schema import load_catalogue
from optimiser.model.batch import BatchModel, python_sum
from physio_fixtures import PINNED, marathon_model, physio_inputs, tri_model
from toy_fixtures import MODEL as TOY

DAY = date(2027, 1, 4)
MODELS = {"exponential": tri_model(),
          "power": tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "power"}),
          "logistic": tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "logistic"}),
          "marathon": marathon_model()}
# exponent 1, no ratio cost and no ratio limit: the cost and feasibility use no exp or power (decision M4-4)
LINEAR_COST = tri_model(fatigue_cost=PINNED["fatigue_cost"] | {"exponent": 1}, acwr_cost_weight=0.0, acwr_max=1e12)
WORKOUTS = {"marathon": physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000).workouts}

def workouts(name): return WORKOUTS.get(name, physio_inputs().workouts)

@st.composite
def state_matrix(draw, model):
    rows = draw(st.integers(0, 12))
    caps = [PINNED["fatigue_cap"][c] for c in model.components]
    def row():
        kind = draw(st.sampled_from(["plain", "plain", "near_cap", "very_fit", "zero"]))
        if kind == "zero":
            return [0.0] * (len(model.sports) + len(caps))
        fit_hi = {"plain": 1.5, "near_cap": 1.0, "very_fit": 3.0}[kind]
        fat_lo = 0.97 if kind == "near_cap" else 0.0
        return ([draw(st.floats(0, fit_hi)) for _ in model.sports]
                + [draw(st.floats(fat_lo * c, c)) for c in caps])
    return np.array([row() for _ in range(rows)], dtype=np.float64).reshape(rows, len(model.sports) + len(caps))

def test_protocol_membership():
    assert isinstance(tri_model(), BatchModel) and not isinstance(TOY, BatchModel)

@pytest.mark.parametrize("name", list(MODELS))
@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_step_batch_matches_step_row_by_row(name, data):
    model = MODELS[name]
    states = data.draw(state_matrix(model))
    w = data.draw(st.sampled_from(workouts(name)))
    feasible, nxt, costs = model.step_batch(states, w)
    scalar = [model.step(tuple(r), DAY, w) for r in states.tolist()]
    assert feasible.dtype == np.bool_ and feasible.tolist() == [r.feasible for r in scalar]       # bit-identical decisions
    kept = [r for r in scalar if r.feasible]
    assert nxt.shape == (len(kept), states.shape[1]) and costs.shape == (len(kept),)
    for got_state, got_cost, r in zip(nxt.tolist(), costs.tolist(), kept):
        assert got_state == pytest.approx(r.next_state, rel=1e-12, abs=1e-12)
        assert got_cost == pytest.approx(r.cost, rel=1e-12, abs=1e-15)
        n = len(model.sports)
        assert got_state[n:] == list(r.next_state[n:])                                           # fatigue is bit-identical

@pytest.mark.parametrize("name", list(MODELS))
@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_box_index_matches_box_key(name, data):
    model = MODELS[name]
    eps = model.default_eps(data.draw(st.sampled_from([0.5, 1.0, 2.0])))
    states = data.draw(state_matrix(model))
    index = model.box_index_batch(states, eps)
    keys = [model.box_key(tuple(r), eps) for r in states.tolist()]
    assert index.dtype == np.int64 and index.shape == (len(keys),)
    assert all(0 <= i < model.box_count(eps) for i in index.tolist())
    for i in range(len(keys)):
        for j in range(len(keys)):
            assert (index[i] == index[j]) == (keys[i] == keys[j])

def test_box_count_is_the_product_of_the_spec_box_counts():
    # the example athlete starts below its potential, so each fitness range reaches lower (was 7 * 15 * 10)
    assert tri_model().box_count(tri_model().default_eps()) == 8 * 16 * 11 * 15 * 15 * 5

def test_empty_input_gives_empty_output():
    model = tri_model()
    feasible, nxt, costs = model.step_batch(np.empty((0, 6)), load_catalogue().by_id("bike_easy_60"))
    assert (feasible.shape, nxt.shape, costs.shape) == ((0,), (0, 6), (0,))
    assert model.box_index_batch(np.empty((0, 6)), model.default_eps()).shape == (0,)

def test_all_rows_infeasible():
    model = tri_model()
    wrecked = np.array([[0.5, 0.5, 0.5, 5000.0, 5000.0, 5000.0]] * 3)
    feasible, nxt, costs = model.step_batch(wrecked, load_catalogue().by_id("bike_easy_60"))
    assert feasible.tolist() == [False] * 3 and nxt.shape == (0, 6) and costs.shape == (0,)
    assert model.step_batch(wrecked, load_catalogue().by_id("rest"))[0].tolist() == [True] * 3

def test_unknown_workout_and_bad_shape_are_errors():
    with pytest.raises(ValueError, match="bike_easy_60"):
        marathon_model().step_batch(np.zeros((1, 3)), load_catalogue().by_id("bike_easy_60"))
    with pytest.raises(ValueError):
        tri_model().step_batch(np.zeros((2, 5)), load_catalogue().by_id("rest"))

def test_box_index_that_would_overflow_is_refused():
    model = tri_model()
    with pytest.raises(ValueError, match="box"):
        model.box_count(model.default_eps(1e-9))             # ~10^9 boxes per dimension: far beyond int64

@settings(max_examples=300, deadline=None)
@given(st.lists(st.lists(st.floats(-1e6, 1e6), min_size=3, max_size=3), min_size=1, max_size=20),
       st.sampled_from([1.0, 1e-9, 1e9]))
def test_python_sum_helper_reproduces_the_builtin_sum(rows, scale):
    rows = [[v * (scale if i == 1 else 1.0) for i, v in enumerate(r)] for r in rows]     # mixed magnitudes force compensation
    columns = [np.array([r[i] for r in rows], dtype=np.float64) for i in range(3)]
    assert python_sum(columns).tolist() == [sum(r) for r in rows]

def _python_sum_every_step(terms):
    """`python_sum` as first written, with the compensation step on the first term too."""
    total, compensation = 0.0, 0.0
    with np.errstate(invalid="ignore", over="ignore"):
        for x in terms:
            t = total + x
            compensation = compensation + np.where(np.abs(total) >= np.abs(x), (total - t) + x, (x - t) + total)
            total = t
        use = (compensation != 0.0) & np.isfinite(compensation)
        return np.asarray(np.where(use, total + compensation, total), dtype=np.float64)

SPECIAL = st.one_of(st.floats(-1e308, 1e308), st.sampled_from([0.0, -0.0, float("inf"), float("-inf"), float("nan"),
                                                                1e308, -1e308, 1e-300]))

@settings(max_examples=400, deadline=None)
@given(st.integers(1, 5).flatmap(lambda n: st.lists(st.lists(SPECIAL, min_size=n, max_size=n), min_size=1, max_size=8)))
def test_python_sum_skips_only_a_first_step_that_changes_nothing(rows):
    columns = [np.array([r[i] for r in rows], dtype=np.float64) for i in range(len(rows[0]))]
    got, want = python_sum(columns), _python_sum_every_step(columns)
    assert np.array_equal(got, want, equal_nan=True) and (np.signbit(got) == np.signbit(want)).all()

def test_python_sum_helper_on_the_classic_case():
    assert python_sum([np.array([0.1]), np.array([0.2]), np.array([0.3])]).tolist() == [sum([0.1, 0.2, 0.3])] == [0.6]

@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_cost_is_bit_identical_when_the_exponent_is_one(data):
    # with exponent 1 no power is taken, and with no ratio cost or limit no exp (the ratio's denominator uses it),
    # so nothing but the summation can differ
    model = LINEAR_COST
    states = data.draw(state_matrix(model))
    w = data.draw(st.sampled_from(physio_inputs().workouts))
    feasible, nxt, costs = model.step_batch(states, w)
    scalar = [model.step(tuple(r), DAY, w) for r in states.tolist()]
    assert costs.tolist() == [r.cost for r in scalar if r.feasible]


def test_the_model_does_not_import_the_search_package():
    import subprocess
    import sys
    code = ("import sys, optimiser.model.physio_v1; "
            "print(sorted(m for m in sys.modules if m == 'optimiser.search' or m.startswith('optimiser.search.')))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


def test_eps_too_fine_lives_beside_the_batch_protocol_and_is_re_exported():
    from optimiser.model.batch import EpsTooFine
    from optimiser.search import batch as search_batch
    assert search_batch.EpsTooFine is EpsTooFine and issubclass(EpsTooFine, ValueError)
