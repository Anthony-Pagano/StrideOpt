import dataclasses, pytest
from datetime import date
from toy_fixtures import REST, tiny_problem
from optimiser.model.toy import ToyEps, ToyModel, ToyWorkout
from optimiser.search.batch import solve_batch
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule, SearchProblem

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

def test_ceiling_rounds_down_not_up():
    # 50 min → 45 usable: hard (60) never fits, so nothing beats all rest; rounding up to 60 would give r r h at 988
    r = solve(tiny_problem(900, ceiling_minutes=50))
    assert outcome(r) == (False, ("rest", "rest", "rest"), 0, 1000)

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

def test_unknown_mode_raises():
    with pytest.raises(ValueError):
        solve(tiny_problem(990), "greedy")

def test_progress_and_meta():
    calls = []
    r = solve(tiny_problem(990), progress=lambda done, total: calls.append((done, total)))
    assert calls == [(1, 3), (2, 3), (3, 3)]
    assert (r.meta.mode, r.meta.eps, r.meta.layers) == ("exact", None, 3)
    assert len(r.meta.labels_per_layer) == 3 and r.meta.max_labels == max(r.meta.labels_per_layer)

def test_same_input_gives_same_schedule():
    p = with_easy(tiny_problem(985, num_days=10))
    assert solve(p).schedule == solve(p).schedule

def test_eps_merging_can_lose_feasibility_and_says_so():
    # Pins a known limitation (docs/decisions.md M1-10): keeping the cheapest label per box can drop
    # the only label able to meet the one-session-per-full-week rule, so eps mode finds no schedule
    # where exact mode does. The error message must say so and point to exact mode.
    model = ToyModel(fitness_decay=1, fatigue_decay=1, fatigue_cap=10, fitness_cap=20, base_time_s=1000,
                     seconds_per_fitness=10, race_fatigue_penalty_s=1, initial_fitness=0, initial_fatigue=0)
    p = SearchProblem(model=model, workouts=(ToyWorkout("rest", 0, 0, 0), ToyWorkout("hard", 60, gain=1, load=9)),
                      start_date=date(2026, 1, 5), num_days=14, ceiling_minutes=180, goal_seconds=2000,
                      initial_state=model.initial_state(None, None))
    r = solve(p)
    assert r.qualified is True and r.total_cost == 54
    with pytest.raises(NoFeasibleSchedule, match="exact mode"):
        solve(p, "eps", ToyEps(2.0, 2.0))


def test_exact_mode_refuses_a_keep_rule():
    with pytest.raises(ValueError, match="keep"):
        solve(tiny_problem(990), "exact", None, keep="fittest")

def test_unknown_keep_rule_is_refused():
    p = tiny_problem(990)
    with pytest.raises(ValueError, match="keep"):
        solve(p, "eps", ToyEps(2.0, 2.0), keep="fastest")
    with pytest.raises(ValueError, match="keep"):
        solve_batch(p, ToyEps(2.0, 2.0), keep="fastest")
