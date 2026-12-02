import dataclasses, pytest
from toy_fixtures import REST, tiny_problem
from optimiser.model.toy import ToyWorkout
from optimiser.search.brute_force import brute_force
from optimiser.search.problem import NoFeasibleSchedule

JUNK = ToyWorkout("junk", 15, gain=0, load=1)     # tires, never improves the time

def outcome(r):
    return (r.qualified, r.schedule, r.total_cost, r.predicted_seconds)

def test_cheapest_qualifier_wins_over_faster_one():
    assert outcome(brute_force(tiny_problem(990))) == (True, ("rest", "rest", "hard"), 6, 988)

def test_only_qualifier_is_returned():
    assert outcome(brute_force(tiny_problem(980))) == (True, ("rest", "hard", "hard"), 16, 976)

def test_time_equal_to_goal_qualifies():
    assert outcome(brute_force(tiny_problem(976))) == (True, ("rest", "hard", "hard"), 16, 976)

def test_no_qualifier_returns_best_time():
    assert outcome(brute_force(tiny_problem(970))) == (False, ("rest", "hard", "hard"), 16, 976)

def test_ceiling_removes_the_two_session_schedules():
    # ceiling 60 leaves rrr (0, 1000), rrh (6, 988), rhr (10, 994), hrr (12, 1000)
    assert outcome(brute_force(tiny_problem(900, ceiling_minutes=60))) == (False, ("rest", "rest", "hard"), 6, 988)

def test_no_qualifier_tie_on_time_takes_lower_cost():
    # every schedule predicts 1000; junk is listed first, so "first found" alone would return junk x3 (cost 3)
    p = dataclasses.replace(tiny_problem(900), workouts=(JUNK, REST))
    assert outcome(brute_force(p)) == (False, ("rest", "rest", "rest"), 0, 1000)

def test_full_week_needs_a_session():
    # Mon-Sun is a full week; cheapest way to hold one session is hard on the last day
    r = brute_force(tiny_problem(2000, num_days=7))
    assert r.schedule.count("hard") == 1 and r.total_cost == 6

def test_partial_week_may_be_all_rest():
    r = brute_force(tiny_problem(2000, num_days=6))               # Mon-Sat
    assert r.schedule == ("rest",) * 6 and r.total_cost == 0

def test_no_feasible_schedule_raises():
    with pytest.raises(NoFeasibleSchedule):
        brute_force(tiny_problem(2000, ceiling_minutes=45, num_days=7))   # full week, hard is 60 min

def test_refuses_oversized_instance():
    with pytest.raises(ValueError, match="max_schedules"):
        brute_force(tiny_problem(990, num_days=30))
