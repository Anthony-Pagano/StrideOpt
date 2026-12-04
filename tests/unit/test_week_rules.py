"""The week rules of spec §7.2.1 in all three searches, on hand-built instances, and the final pick (§7.5)."""
import dataclasses, math, pytest
from datetime import date
from toy_fixtures import HARD, MODEL, REST, tiny_problem
from physio_fixtures import physio_inputs, tri_model
from optimiser.model.toy import ToyEps, ToyWorkout
from optimiser.search.batch import solve_batch
from optimiser.search.brute_force import brute_force
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule, SearchProblem, TaperWeek, WeekRules, taper_weeks

MON = date(2026, 1, 5)

def outcome(r):
    return (r.qualified, r.schedule, r.total_cost, r.predicted_seconds)

def rules_for(p, minimums=None, fractions=None, caps=None, tolerance=0.0):
    """Week rules for problem `p`: `fractions` and `caps` map a slot to its entry, the rest are None."""
    fractions, caps = fractions or {}, caps or {}
    return WeekRules(min_week_units=minimums or {},
                     week_cap_fraction=tuple(fractions.get(d) for d in range(p.num_days)),
                     session_cap_minutes=tuple(caps.get(d) for d in range(p.num_days)),
                     pick_tolerance=tolerance)

def with_rules(p, **kw):
    return dataclasses.replace(p, rules=rules_for(p, **kw))

SEARCHES = {
    "exact": solve,
    "eps": lambda p: solve(p, "eps", ToyEps(0.5, 0.5)),      # toy states are integers: these boxes never merge
    "brute_force": brute_force,
}

def each_search(p):
    """The outcome of every search on `p`, which must agree."""
    got = {name: outcome(run(p)) for name, run in SEARCHES.items()}
    assert len(set(got.values())) == 1, got
    return got["exact"]

# ---- WeekRules and SearchProblem validation ----------------------------------------------

@pytest.mark.parametrize("change, message", [
    ({"min_week_units": {date(2026, 1, 6): 1}}, "Mondays"),
    ({"min_week_units": {MON: -1}}, "non-negative"),
    ({"week_cap_fraction": (-0.5, None, None)}, "week_cap_fraction"),
    ({"week_cap_fraction": (float("inf"), None, None)}, "week_cap_fraction"),
    ({"session_cap_minutes": ({"run": -15}, None, None)}, "session_cap_minutes"),
    ({"pick_tolerance": -0.01}, "pick_tolerance"),
    ({"pick_tolerance": float("nan")}, "pick_tolerance"),
])
def test_invalid_week_rules_are_rejected(change, message):
    good = rules_for(tiny_problem(990))
    with pytest.raises(ValueError, match=message):
        dataclasses.replace(good, **change)

@pytest.mark.parametrize("field", ["week_cap_fraction", "session_cap_minutes"])
def test_per_slot_rules_must_cover_every_slot(field):
    p = tiny_problem(990)
    rules = dataclasses.replace(rules_for(p), **{field: (None, None)})
    with pytest.raises(ValueError, match=field):
        dataclasses.replace(p, rules=rules)

# ---- taper weeks (spec §7.2.1 examples) ----------------------------------------------------

@pytest.mark.parametrize("race_day, expected", [
    # Sunday race: the 14 days are Sun 14 – Sat 27 Mar; the week of 8 Mar is in by its Sunday alone
    (date(2027, 3, 28), [(date(2027, 3, 8), 7, False), (date(2027, 3, 15), 7, False), (date(2027, 3, 22), 6, True)]),
    # Wednesday race: Wed 10 – Tue 23 Mar; race week holds Monday and Tuesday
    (date(2027, 3, 24), [(date(2027, 3, 8), 7, False), (date(2027, 3, 15), 7, False), (date(2027, 3, 22), 2, True)]),
    # Monday race: Mon 8 – Sun 21 Mar, two full weeks; the race's own week has no slot
    (date(2027, 3, 22), [(date(2027, 3, 8), 7, False), (date(2027, 3, 15), 7, True)]),
])
def test_taper_weeks_for_a_sunday_a_wednesday_and_a_monday_race(race_day, expected):
    assert taper_weeks(date(2026, 12, 1), race_day, 14) == tuple(TaperWeek(*w) for w in expected)

def test_a_taper_week_the_block_starts_inside_counts_only_its_slots():
    # block from Thu 18 Mar, Wednesday race on 24 Mar: 4 slots in the week of 15 Mar, 2 in race week
    assert taper_weeks(date(2027, 3, 18), date(2027, 3, 24), 14) == (
        TaperWeek(date(2027, 3, 15), 4, False), TaperWeek(date(2027, 3, 22), 2, True))

def test_a_shorter_taper_inside_race_week():
    # 7-day taper before a Sunday race: Sun 21 – Sat 27 Mar
    assert taper_weeks(date(2027, 1, 4), date(2027, 3, 28), 7) == (
        TaperWeek(date(2027, 3, 15), 7, False), TaperWeek(date(2027, 3, 22), 6, True))

def test_taper_days_must_be_positive():
    with pytest.raises(ValueError, match="taper_days"):
        taper_weeks(date(2027, 1, 4), date(2027, 3, 28), 0)

# ---- no rules, or rules that say nothing -----------------------------------------------------

@pytest.mark.parametrize("goal", [990, 980, 970])
def test_empty_week_rules_change_nothing(goal):
    p = tiny_problem(goal, num_days=7)
    plain, empty = solve(p), solve(with_rules(p))
    assert outcome(empty) == outcome(plain) and empty.meta.labels_per_layer == plain.meta.labels_per_layer

# ---- 1. session cap --------------------------------------------------------------------------

def test_session_cap_keeps_a_long_session_off_its_day():
    # without the cap: r r h (6, 988) is the cheapest to reach 990. A 45-min cap on the last day leaves
    # r r r (0, 1000), r h r (10, 994), h r r (12, 1000) and h h r (24, 982): only h h r reaches 990
    p = with_rules(tiny_problem(990), caps={2: {"toy": 45}})
    assert each_search(p) == (True, ("hard", "hard", "rest"), 24, 982)

def test_session_cap_reads_the_workout_sport():
    p = with_rules(tiny_problem(990), caps={2: {"run": 45}})          # no cap on "toy"
    assert each_search(p) == (True, ("rest", "rest", "hard"), 6, 988)

def test_session_cap_equal_to_the_duration_allows_it():
    p = with_rules(tiny_problem(990), caps={2: {"toy": 60}})
    assert each_search(p) == (True, ("rest", "rest", "hard"), 6, 988)

# ---- 2. week cap -----------------------------------------------------------------------------

def test_week_cap_reads_the_state_before_the_step():
    # fitness 0 before the step: 0 chronic minutes, so the hard session is refused; after it the toy's
    # fitness would be 3 (45 chronic minutes) and 60 <= 2.0 * 45 would allow it
    p = tiny_problem(990, num_days=1)
    assert outcome(solve(p)) == (True, ("hard",), 6, 988)
    assert each_search(with_rules(p, fractions={0: 2.0})) == (False, ("rest",), 0, 1000)

def test_week_cap_counts_the_whole_week_so_far():
    # fitness 10 (150 chronic minutes) at the start; after one hard session fitness is 12 (180 minutes).
    # The second hard session brings the week to 120 min: refused at 0.5 (90), allowed at 0.7 (126)
    model = dataclasses.replace(MODEL, initial_fitness=10)
    p = dataclasses.replace(tiny_problem(900, num_days=2), model=model, initial_state=(10, 0))
    assert solve(p).schedule == ("hard", "hard")
    assert each_search(with_rules(p, fractions={0: 0.5, 1: 0.5}))[1].count("hard") == 1
    assert each_search(with_rules(p, fractions={0: 0.7, 1: 0.7}))[1] == ("hard", "hard")

def test_week_cap_never_refuses_rest():
    p = with_rules(tiny_problem(2000), fractions={0: 0.0, 1: 0.0, 2: 0.0})
    assert each_search(p) == (True, ("rest",) * 3, 0, 1000)

# ---- 3. weekly minimum -----------------------------------------------------------------------

def test_minimum_is_checked_on_sunday():
    p = with_rules(tiny_problem(2000, num_days=7), minimums={MON: 8})     # 120 min: two hard sessions
    r = each_search(p)
    assert r[1].count("hard") == 2

def test_minimum_is_checked_on_the_blocks_last_day():
    # Mon–Wed, a partial last week: without the rule all rest; with 60 min it needs one hard session
    p = tiny_problem(2000)
    assert outcome(solve(p))[1] == ("rest",) * 3
    assert each_search(with_rules(p, minimums={MON: 4})) == (True, ("rest", "rest", "hard"), 6, 988)

def test_minimum_of_a_partial_first_week_closes_on_its_sunday():
    # Sat, Sun, Mon: the week of 5 Jan closes on Sunday and needs a hard session there or on Saturday;
    # the cheapest is r h r (10), and the Monday week has no minimum
    p = with_rules(tiny_problem(2000, start=date(2026, 1, 10)), minimums={MON: 4})
    assert each_search(p) == (True, ("rest", "hard", "rest"), 10, 994)

# ---- 4. the final pick -----------------------------------------------------------------------
# tiny_problem: r h h (16, 976), h r h (18, 982), h h r (24, 982), r r h (6, 988), r h r (10, 994),
# r r r (0, 1000), h r r (12, 1000); none reaches 970

@pytest.mark.parametrize("tolerance, expected", [
    (0.0, (False, ("rest", "hard", "hard"), 16, 976)),        # the strictly fastest
    (0.012, (False, ("rest", "hard", "hard"), 16, 976)),      # 987.7: 982 is within but costs more
    (0.013, (False, ("rest", "rest", "hard"), 6, 988)),       # 988.7: the cheaper 988 is within
    (0.03, (False, ("rest", "rest", "rest"), 0, 1000)),       # 1005.3: everything is within
])
def test_final_pick_takes_the_cheapest_plan_within_the_tolerance(tolerance, expected):
    assert each_search(with_rules(tiny_problem(970), tolerance=tolerance)) == expected

def test_a_plan_that_reaches_the_goal_ignores_the_tolerance():
    # only r h h reaches 980; r r r is cheaper and within 5 % of it, but does not reach the goal
    assert each_search(with_rules(tiny_problem(980), tolerance=0.05)) == (True, ("rest", "hard", "hard"), 16, 976)

def test_final_pick_ties_on_cost_go_to_the_faster():
    # a free session (no fatigue, so no cost): every plan costs 0 and all are within 3 % of the fastest,
    # f f f (fitness 3, 5, 7, then 6 overnight: 940 s); the tie on cost goes to it, not to the first label
    free = ToyWorkout("free", 15, gain=3, load=0)
    p = dataclasses.replace(tiny_problem(900), workouts=(REST, free))
    assert each_search(with_rules(p, tolerance=0.03)) == (False, ("free",) * 3, 0, 940)

# ---- the rule that emptied a layer -----------------------------------------------------------

def raises_naming(p, text):
    for name, run in SEARCHES.items():
        with pytest.raises(NoFeasibleSchedule, match=text):
            run(p)
    with pytest.raises(NoFeasibleSchedule, match="exact mode"):
        SEARCHES["eps"](p)

def test_message_names_the_weekly_minimum():
    p = with_rules(tiny_problem(2000, num_days=7), minimums={MON: 12})    # 180 min under a 120-min ceiling
    raises_naming(p, r"the weekly minimum of 180 min for the week of 2026-01-05")

def test_message_says_the_taper_cap_held_the_week_down():
    p = with_rules(tiny_problem(2000), minimums={MON: 4}, fractions={0: 0.5, 1: 0.5, 2: 0.5})
    with pytest.raises(NoFeasibleSchedule, match=r"weekly minimum of 60 min .*\(the taper cap refused workouts that week\)"):
        solve(p)

def test_message_names_the_taper_cap():
    p = with_rules(dataclasses.replace(tiny_problem(2000), workouts=(HARD,)), fractions={1: 0.1})
    raises_naming(p, "the taper cap for the week of 2026-01-05")

def test_message_names_the_session_cap():
    p = with_rules(dataclasses.replace(tiny_problem(2000), workouts=(HARD,)), caps={0: {"toy": 30}})
    raises_naming(p, "the late long-session cap on 2026-01-05")

def test_message_names_the_ceiling():
    p = dataclasses.replace(tiny_problem(2000, ceiling_minutes=45, num_days=2), workouts=(HARD,))
    raises_naming(p, "the weekly ceiling of 45 min")

def test_message_names_the_model():
    heavy = ToyWorkout("heavy", 15, gain=1, load=11)          # over the toy's fatigue cap of 10
    raises_naming(dataclasses.replace(tiny_problem(2000), workouts=(heavy,)), "the athlete model's feasibility")

def test_message_names_the_one_session_rule():
    raises_naming(tiny_problem(2000, ceiling_minutes=45, num_days=7),
                  "the one-session-per-full-week rule for the week of 2026-01-05")

# ---- the array search on the physio model ------------------------------------------------------

def physio_week(rules_kw, ceiling=600):
    by_id = {w.id: w for w in physio_inputs().workouts}
    m = tri_model()
    p = SearchProblem(model=m, workouts=tuple(by_id[i] for i in ("rest", "bike_easy_60", "run_easy_45")),
                      start_date=date(2027, 1, 4), num_days=7, ceiling_minutes=ceiling, goal_seconds=19000,
                      initial_state=m.initial_state())
    return with_rules(p, **rules_kw), m.default_eps()

def test_array_search_applies_the_minimum_and_the_week_cap_as_the_reference_does():
    p, eps = physio_week({"minimums": {date(2027, 1, 4): 12}, "fractions": {d: 0.45 for d in range(7)},
                          "caps": {6: {"bike": 45}}})
    got, ref = solve_batch(p, eps), solve(p, "eps", eps)
    assert (got.schedule, got.meta.labels_per_layer) == (ref.schedule, ref.meta.labels_per_layer)
    assert got.schedule[6] != "bike_easy_60"                               # the 45-min cap on Sunday
    by_id, state, week = {w.id: w for w in p.workouts}, p.initial_state, 0
    capped = False
    for d, wid in enumerate(got.schedule):                                 # replay: the cap held every day
        w = by_id[wid]
        limit = 0.45 * p.model.chronic_weekly_minutes(state)
        assert w.duration_min == 0 or week + w.duration_min <= limit
        capped = capped or week + 60 > limit                               # a bike session would be refused
        week += w.duration_min
        state = p.model.step(state, p.start_date, w).next_state
    assert week >= 180 and capped                                          # the minimum held, the cap bit

def test_array_search_names_the_same_rule():
    p, eps = physio_week({"minimums": {date(2027, 1, 4): 40}})            # 600 min: more than 0.4 of chronic
    p = dataclasses.replace(p, rules=dataclasses.replace(p.rules, week_cap_fraction=(0.4,) * 7))
    with pytest.raises(NoFeasibleSchedule) as ref:
        solve(p, "eps", eps)
    with pytest.raises(NoFeasibleSchedule) as got:
        solve_batch(p, eps)
    assert str(got.value) == str(ref.value)
    assert "weekly minimum of 600 min for the week of 2027-01-04 (the taper cap refused" in str(got.value)

def test_a_week_at_exactly_the_cap_is_allowed_in_both_searches():
    m = tri_model()
    bike = next(w for w in physio_inputs().workouts if w.id == "bike_easy_60")
    chronic = m.chronic_weekly_minutes(m.initial_state())
    fraction = 60 / chronic
    assert fraction * chronic == 60.0                                      # the cap is exactly the session
    p = SearchProblem(model=m, workouts=(bike,), start_date=date(2027, 1, 4), num_days=1, ceiling_minutes=600,
                      goal_seconds=19000, initial_state=m.initial_state())
    p = with_rules(p, fractions={0: fraction})
    eps = m.default_eps()
    assert solve_batch(p, eps).schedule == solve(p, "eps", eps).schedule == ("bike_easy_60",)
    tighter = with_rules(p, fractions={0: math.nextafter(fraction, 0)})
    for run in (lambda q: solve(q, "eps", eps), lambda q: solve_batch(q, eps)):
        with pytest.raises(NoFeasibleSchedule, match="the taper cap"):
            run(tighter)
