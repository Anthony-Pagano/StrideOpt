import dataclasses, pytest
from datetime import date
from toy_fixtures import REST, tiny_problem
from optimiser.model.toy import ToyEps, ToyWorkout
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule

EASY = ToyWorkout("easy", 30, gain=1, load=1)

def outcome(r):
    return (r.qualified, r.schedule, r.total_cost, r.predicted_seconds)

@pytest.mark.parametrize("goal, expected", [
    (990, (True, ("rest", "rest", "hard"), 6, 988)),
    (980, (True, ("rest", "hard", "hard"), 16, 976)),
    (976, (True, ("rest", "hard", "hard"), 16, 976)),     # equality qualifies
    (970, (False, ("rest", "hard", "hard"), 16, 976)),    # fallback: best time
])
def test_matches_hand_computed_table(goal, expected):
    assert outcome(solve(tiny_problem(goal))) == expected

def with_easy(p):
    return dataclasses.replace(p, workouts=p.workouts + (EASY,))

def test_partial_first_week_exempt_full_second_week_needs_session():
    # Wed 7 Jan … Sun 18 Jan: slots 0–4 are a partial week, slots 5–11 a full one
    r = solve(with_easy(tiny_problem(2000, start=date(2026, 1, 7), num_days=12)))
    assert r.schedule[:5] == ("rest",) * 5
    assert sorted(r.schedule[5:]) == ["easy"] + ["rest"] * 6
    assert r.total_cost == 1

def test_partial_last_week_exempt():
    r = solve(with_easy(tiny_problem(2000, num_days=6)))           # Mon–Sat
    assert r.schedule == ("rest",) * 6

def test_ceiling_applies_inside_a_partial_week():
    # Wed–Fri, ceiling 60: at most one hard, so the 976 plan (two hards) is unreachable
    r = solve(tiny_problem(900, ceiling_minutes=60, start=date(2026, 1, 7)))
    assert outcome(r) == (False, ("rest", "rest", "hard"), 6, 988)

def test_counter_resets_on_monday():
    # Sat, Sun, Mon with ceiling 60. Two hards fit only if they sit in different weeks:
    # r h h (16, 976) and h r h (18, 982) are allowed, h h r is not. Without the reset nothing beats 988.
    r = solve(tiny_problem(985, ceiling_minutes=60, start=date(2026, 1, 10)))
    assert outcome(r) == (True, ("rest", "hard", "hard"), 16, 976)

def test_no_qualifier_tie_on_time_takes_lower_cost():
    # every schedule predicts 1000; junk is listed first, so label order alone would return junk ×3 (cost 3)
    junk = ToyWorkout("junk", 15, gain=0, load=1)
    p = dataclasses.replace(tiny_problem(900), workouts=(junk, REST))
    assert outcome(solve(p)) == (False, ("rest", "rest", "rest"), 0, 1000)

def test_ceiling_not_multiple_of_15_rounds_down():
    p = with_easy(tiny_problem(2000, ceiling_minutes=50, num_days=7))   # 45 usable: easy fits, hard does not
    r = solve(p)
    assert "hard" not in r.schedule and r.schedule.count("easy") == 1

def test_no_feasible_schedule_raises():
    with pytest.raises(NoFeasibleSchedule):
        solve(tiny_problem(2000, ceiling_minutes=45, num_days=7))

def test_eps_mode_with_fine_boxes_matches_exact():
    for goal in (990, 980, 970):
        assert outcome(solve(tiny_problem(goal), "eps", ToyEps(0.5, 0.5))) == outcome(solve(tiny_problem(goal)))

def test_mode_and_eps_must_agree():
    with pytest.raises(ValueError):
        solve(tiny_problem(990), "eps")
    with pytest.raises(ValueError):
        solve(tiny_problem(990), "exact", ToyEps(1, 1))

def test_progress_and_meta():
    calls = []
    r = solve(tiny_problem(990), progress=lambda done, total: calls.append((done, total)))
    assert calls == [(1, 3), (2, 3), (3, 3)]
    assert (r.meta.mode, r.meta.eps, r.meta.layers) == ("exact", None, 3)
    assert len(r.meta.labels_per_layer) == 3 and r.meta.max_labels == max(r.meta.labels_per_layer)

def test_same_input_gives_same_schedule():
    p = with_easy(tiny_problem(985, num_days=10))
    assert solve(p).schedule == solve(p).schedule
