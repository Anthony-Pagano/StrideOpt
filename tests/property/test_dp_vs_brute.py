import dataclasses, itertools, re
from datetime import timedelta
import pytest
from hypothesis import given, settings, strategies as st
from checks import simulate
from strategies import (full_week_toy_problems, full_week_toy_problems_with_rules, toy_problems,
                        toy_problems_with_rules, unreachable_goal_toy_problems)
from optimiser.model.toy import ToyEps
from optimiser.search.brute_force import brute_force
from optimiser.search.dp import solve
from optimiser.search.problem import (
    NoFeasibleSchedule, WeekRules, check_state_free_rules, monday_of, needed_week_units)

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

# Week rules (spec §7.2.1): random minimums, week caps, session caps and pick tolerances. The week cap
# reads the toy's chronic minutes (15 per unit of fitness), which rise with fitness, so exact mode
# must still equal brute force.
@settings(max_examples=300, deadline=None)
@given(toy_problems_with_rules(max_days=7, max_k=5))
def test_exact_dp_equals_brute_force_with_week_rules(problem):
    agree(problem, solve)

@settings(max_examples=200, deadline=None)
@given(toy_problems_with_rules(max_days=10, max_k=3))
def test_exact_dp_equals_brute_force_with_week_rules_across_week_boundaries(problem):
    agree(problem, solve)

@settings(max_examples=200, deadline=None)
@given(full_week_toy_problems_with_rules())
def test_exact_dp_equals_brute_force_with_week_rules_over_a_full_week(problem):
    agree(problem, solve)

@settings(max_examples=200, deadline=None)
@given(toy_problems_with_rules(max_days=7, max_k=5))
def test_eps_to_zero_reproduces_exact_with_week_rules(problem):
    agree(problem, lambda p: solve(p, "eps", ToyEps(0.5, 0.5)))

@settings(max_examples=100, deadline=None)
@given(toy_problems(max_days=10, max_k=4))
def test_week_rules_that_say_nothing_change_nothing(problem):
    empty = dataclasses.replace(problem, rules=WeekRules(
        min_week_units={}, week_cap_fraction=(None,) * problem.num_days,
        session_cap_minutes=(None,) * problem.num_days, pick_tolerance=0.0))
    for run in (solve, lambda p: solve(p, "eps", ToyEps(2.0, 2.0))):
        try:
            plain = run(problem)
        except NoFeasibleSchedule as exc:
            with pytest.raises(NoFeasibleSchedule, match=re.escape(str(exc))):
                run(empty)
            continue
        got = run(empty)
        assert (got.qualified, got.schedule, got.total_cost, got.predicted_seconds, got.meta.labels_per_layer) == \
               (plain.qualified, plain.schedule, plain.total_cost, plain.predicted_seconds, plain.meta.labels_per_layer)

# No plan reaches the goal, so the pick within the tolerance of the fastest (spec §7.5) decides every
# draw with a plan; in the strategies above it decides only about 1 % of draws.
@settings(max_examples=300, deadline=None)
@given(unreachable_goal_toy_problems())
def test_exact_dp_equals_brute_force_on_the_pick_within_the_tolerance(problem):
    agree(problem, solve)


# ---- the check before the search and the minimum within reach (decisions TL-16, TL-17) ----------------

RULED = st.one_of(toy_problems_with_rules(max_days=8, max_k=3), full_week_toy_problems_with_rules())

@settings(max_examples=300, deadline=None)
@given(RULED)
def test_a_state_free_refusal_means_brute_force_finds_no_schedule(problem):
    try:
        check_state_free_rules(problem)
    except NoFeasibleSchedule as exc:
        assert exc.state_free
        with pytest.raises(NoFeasibleSchedule):
            brute_force(problem)

@settings(max_examples=200, deadline=None)
@given(toy_problems_with_rules(max_days=8, max_k=3))
def test_every_schedule_that_meets_the_minimums_keeps_within_reach_of_them(problem):
    # whatever the model: every schedule the session caps, the ceiling and the weekly minimums allow has, after
    # each day, at least the week counter needed_week_units asks, so the bound drops no plan any search could keep
    rules, needs = problem.rules, needed_week_units(problem)
    days = [problem.start_date + timedelta(days=d) for d in range(problem.num_days)]
    for schedule in itertools.product(problem.workouts, repeat=problem.num_days):
        week, counters, allowed = 0, [], True
        for d, (day, w) in enumerate(zip(days, schedule)):
            caps = rules.session_cap_minutes[d]
            if caps is not None and caps.get(w.sport) is not None and w.duration_min > caps[w.sport]:
                allowed = False
                break
            week = (0 if day.weekday() == 0 else week) + w.duration_min // 15
            if week > problem.ceiling_units:
                allowed = False
                break
            counters.append(week)
            closes = day.weekday() == 6 or d == problem.num_days - 1
            if closes and week < rules.min_week_units.get(monday_of(day), 0):
                allowed = False
                break
        if allowed:
            assert all(c >= n for c, n in zip(counters, needs)), (schedule, counters, needs)
