import pytest
from hypothesis import given, settings, strategies as st
from checks import simulate
from strategies import toy_problems
from optimiser.model.toy import ToyEps
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule

@settings(max_examples=100, deadline=None)
@given(toy_problems(max_days=35, max_k=5), st.sampled_from([None, ToyEps(2.0, 2.0), ToyEps(5.0, 3.0)]))
def test_returned_plans_obey_every_rule_and_report_true_totals(problem, eps):
    try:
        r = solve(problem, "eps", eps) if eps else solve(problem)
    except NoFeasibleSchedule:
        return
    assert len(r.schedule) == problem.num_days
    assert simulate(problem, r.schedule) == pytest.approx((r.total_cost, r.predicted_seconds), abs=1e-9)
    assert r.qualified == (r.predicted_seconds <= problem.goal_seconds)
