import pytest
from hypothesis import given, settings
from checks import simulate
from strategies import full_week_toy_problems, toy_problems
from optimiser.model.toy import ToyEps
from optimiser.search.brute_force import brute_force
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule

def agree(problem, dp_run):
    try:
        ref = brute_force(problem)
    except NoFeasibleSchedule:
        with pytest.raises(NoFeasibleSchedule):
            dp_run(problem)
        return
    got = dp_run(problem)
    assert got.qualified == ref.qualified
    assert got.total_cost == pytest.approx(ref.total_cost, abs=1e-9)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, abs=1e-9)
    assert simulate(problem, got.schedule) == pytest.approx((got.total_cost, got.predicted_seconds), abs=1e-9)

@settings(max_examples=200, deadline=None)
@given(toy_problems(max_days=7, max_k=6))
def test_exact_dp_equals_brute_force(problem):
    agree(problem, solve)

# 10 days contain a full Monday–Sunday week only for some start days; the full-week case is
# covered by test_exact_dp_equals_brute_force_when_a_full_week_needs_a_session below.
@settings(max_examples=200, deadline=None)
@given(toy_problems(max_days=10, max_k=3))
def test_exact_dp_equals_brute_force_across_week_boundaries(problem):
    agree(problem, solve)

@settings(max_examples=200, deadline=None)
@given(toy_problems(max_days=7, max_k=6))
def test_eps_to_zero_reproduces_exact(problem):            # toy states are integers; 0.5-wide boxes never merge two
    agree(problem, lambda p: solve(p, "eps", ToyEps(0.5, 0.5)))

@settings(max_examples=200, deadline=None)
@given(full_week_toy_problems())
def test_exact_dp_equals_brute_force_when_a_full_week_needs_a_session(problem):
    agree(problem, solve)
