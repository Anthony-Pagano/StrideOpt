"""The week rules of spec §7.2.1 in all three searches, on hand-built instances, and the final pick (§7.5)."""
import dataclasses, math, pytest
from datetime import date, timedelta
from toy_fixtures import HARD, MODEL, REST, tiny_problem
from physio_fixtures import physio_inputs, tri_model
from optimiser.model.toy import ToyEps, ToyWorkout
from optimiser.search.batch import solve_batch
from optimiser.search.brute_force import brute_force
from optimiser.search.dp import solve
from optimiser.search.problem import (
    NoFeasibleSchedule, SearchProblem, TaperWeek, WeekRules, check_state_free_rules, empty_layer_message,
    needed_week_units, taper_weeks)

MON = date(2026, 1, 5)

def outcome(r):
    return (r.qualified, r.schedule, r.total_cost, r.predicted_seconds)

def rules_for(p, minimums=None, fractions=None, caps=None, tolerance=0.0, floors=None):
    """Week rules for problem `p`: `fractions` and `caps` map a slot to its entry, the rest are None."""
    fractions, caps = fractions or {}, caps or {}
    return WeekRules(min_week_units=minimums or {},
                     week_cap_fraction=tuple(fractions.get(d) for d in range(p.num_days)),
                     session_cap_minutes=tuple(caps.get(d) for d in range(p.num_days)),
                     pick_tolerance=tolerance, week_cap_floor_units=floors or {})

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
    ({"week_cap_floor_units": {date(2026, 1, 6): 2}}, "week_cap_floor_units must be keyed by Mondays"),
    ({"week_cap_floor_units": {MON: 1.5}}, "week_cap_floor_units must be non-negative integers"),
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

def weeks(*entries):
    return tuple(TaperWeek(date(2027, 3, day), slots, race) for day, slots, race in entries)

@pytest.mark.parametrize("race_day, expected", [
    # Sunday: the race's week has 6 block days (Mon–Sat), so it is the race step; 13-day taper
    (28, weeks((15, 7, False), (22, 6, True))),
    # Monday: the race's week has no block day; the last full week is the race step; 14 days
    (22, weeks((8, 7, False), (15, 7, True))),
    # Wednesday: Mon–Tue (2 days) join the last full week in the race step; 16 days
    (24, weeks((8, 7, False), (15, 7, True), (22, 2, True))),
    # Thursday: Mon–Wed (3 days) join it too; 17 days
    (25, weeks((8, 7, False), (15, 7, True), (22, 3, True))),
    # Friday: Mon–Thu (4 days) is the race step on its own; 11 days
    (26, weeks((15, 7, False), (22, 4, True))),
])
def test_taper_weeks_with_two_steps_for_each_race_weekday(race_day, expected):
    assert taper_weeks(date(2026, 12, 1), date(2027, 3, race_day), 2) == expected

@pytest.mark.parametrize("race_day, expected", [
    (28, weeks((22, 6, True))),
    (24, weeks((15, 7, True), (22, 2, True))),
])
def test_one_taper_step_has_no_step_down_week(race_day, expected):
    assert taper_weeks(date(2026, 12, 1), date(2027, 3, race_day), 1) == expected

def test_a_taper_week_the_block_starts_inside_counts_only_its_block_days():
    # block from Thu 18 Mar, Friday race on 26 Mar: 4 block days in each week
    assert taper_weeks(date(2027, 3, 18), date(2027, 3, 26), 2) == weeks((15, 4, False), (22, 4, True))

def test_a_block_without_a_four_day_week_is_all_race_step():
    assert taper_weeks(date(2027, 3, 22), date(2027, 3, 25), 2) == weeks((22, 3, True))
    assert taper_weeks(date(2027, 3, 25), date(2027, 3, 25), 2) == ()

def test_taper_steps_must_be_positive():
    with pytest.raises(ValueError, match="steps"):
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

def test_the_week_cap_never_falls_below_its_floor():
    # fitness 0: 0 chronic minutes, so 0.5 of them caps the week at 0 and the hard session is refused (all rest).
    # A floor of one hard session (4 units) lets one in, whatever the state; a second still has to fit the cap
    p = tiny_problem(2000)
    capped = {d: 0.5 for d in range(3)}
    assert each_search(with_rules(p, fractions=capped)) == (True, ("rest",) * 3, 0, 1000)
    r = each_search(with_rules(dataclasses.replace(p, goal_seconds=990), fractions=capped, floors={MON: 4}))
    assert r == (True, ("rest", "rest", "hard"), 6, 988)
    assert each_search(with_rules(p, fractions=capped, floors={MON: 3})) == (True, ("rest",) * 3, 0, 1000)

def test_the_cap_floor_and_the_minimum_combine_as_their_maximum():
    p = with_rules(tiny_problem(2000), minimums={MON: 4}, fractions={d: 0.0 for d in range(3)}, floors={MON: 2})
    assert p.rules.cap_floor_minutes(MON) == 60.0
    assert each_search(p) == (True, ("rest", "rest", "hard"), 6, 988)
    assert rules_for(tiny_problem(2000), minimums={MON: 1}, floors={MON: 3}).cap_floor_minutes(MON) == 45.0
    assert rules_for(tiny_problem(2000)).cap_floor_minutes(MON) == 0.0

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

def raises_naming(p, text, eps_note=True):
    for name, run in SEARCHES.items():
        with pytest.raises(NoFeasibleSchedule, match=text):
            run(p)
    with pytest.raises(NoFeasibleSchedule) as error:
        SEARCHES["eps"](p)
    assert ("exact mode" in str(error.value)) == eps_note

def model_bound_minimum():
    """Seven hard sessions in a row fill a 420-min ceiling exactly, so the durations reach a 420-min minimum,
    but the toy's fatigue cap refuses a third hard day in a row: only the model's states rule it out."""
    return with_rules(tiny_problem(2000, ceiling_minutes=420, num_days=7), minimums={MON: 28})

def test_message_names_the_weekly_minimum():
    raises_naming(model_bound_minimum(), r"the weekly minimum of 420 min for the week of 2026-01-05")

def test_a_weekly_minimum_message_says_what_changes_it():
    # the minimum comes from the profile: the message names it and its week and says what changes it. eps
    # merging can also cause it (make_plan retries at a finer eps), so in eps mode it says so; exact mode does not
    p = model_bound_minimum()
    for name in ("exact", "eps"):                          # the array search: test_array_search_names_the_same_rule
        with pytest.raises(NoFeasibleSchedule) as error:
            SEARCHES[name](p)
        text = str(error.value)
        assert text.startswith("no schedule meets the weekly minimum of 420 min for the week of 2026-01-05")
        assert "a lower recent-training figure or a higher ceiling changes it" in text
        assert ("exact mode (or a finer eps) may find one" in text) == (name == "eps")
        assert error.value.rule == "minimum"

def test_the_week_cap_never_falls_below_the_weeks_minimum():
    # fitness 0: 0 chronic minutes, so 0.5 of them caps the week at 0, below its 60-min minimum. The cap
    # is raised to the minimum: one hard session fits, and the cheapest plan is r r h
    p = with_rules(tiny_problem(2000), minimums={MON: 4}, fractions={0: 0.5, 1: 0.5, 2: 0.5})
    assert p.model.chronic_weekly_minutes(p.initial_state) == 0
    assert each_search(p) == (True, ("rest", "rest", "hard"), 6, 988)

def test_message_says_the_taper_cap_held_the_week_down():
    # a 45-min minimum raises the cap to 45 min only: the 60-min session cannot fit, so the minimum fails
    p = with_rules(tiny_problem(2000), minimums={MON: 3}, fractions={0: 0.5, 1: 0.5, 2: 0.5})
    with pytest.raises(NoFeasibleSchedule, match=r"weekly minimum of 45 min .*\(the taper cap refused workouts that week\)"):
        solve(p)

def test_message_names_the_taper_cap():
    p = with_rules(dataclasses.replace(tiny_problem(2000), workouts=(HARD,)), fractions={1: 0.1})
    raises_naming(p, "the taper cap for the week of 2026-01-05")

def test_message_names_the_session_cap():
    # the session cap does not depend on the state: no mode and no eps can help, so the message suggests neither
    p = with_rules(dataclasses.replace(tiny_problem(2000), workouts=(HARD,)), caps={0: {"toy": 30}})
    raises_naming(p, "the late long-session cap on 2026-01-05", eps_note=False)
    with pytest.raises(NoFeasibleSchedule, match="no eps or mode changes it") as error:
        SEARCHES["eps"](p)
    assert error.value.rule == "session_cap"

def test_one_session_message_names_the_taper_cap():
    # fitness 0 caps a full week at 0 min: the hard session is refused every day, and the one-session rule empties
    # the layer. The message says the taper cap refused workouts; a floor of one session lifts it (decision TL-11)
    p = tiny_problem(2000, num_days=7)
    capped = {d: 0.5 for d in range(7)}
    capped_p = with_rules(p, fractions=capped)
    for name in ("exact", "eps"):
        with pytest.raises(NoFeasibleSchedule, match=r"one-session-per-full-week rule for the week of 2026-01-05 "
                                                     r"\(the taper cap refused workouts that week\)") as error:
            SEARCHES[name](capped_p)
        assert "exact mode" not in str(error.value)          # the first week: exact mode fails too (final review N2)
    with pytest.raises(NoFeasibleSchedule, match="one-session-per-full-week rule.*the taper cap for the week of"):
        brute_force(capped_p)                                 # brute force lists every rule that refused a schedule
    assert each_search(with_rules(p, fractions=capped, floors={MON: 4}))[1].count("hard") == 1

def test_message_names_the_ceiling():
    # no session fits under the ceiling whatever the week so far: refused before the search, in every mode (TL-16)
    p = dataclasses.replace(tiny_problem(2000, ceiling_minutes=45, num_days=2), workouts=(HARD,))
    raises_naming(p, "the weekly ceiling of 45 min", eps_note=False)
    physio, eps = physio_week({}, ceiling=30)            # the array search too: no rest, no session under 30 min
    with pytest.raises(NoFeasibleSchedule) as error:
        solve_batch(dataclasses.replace(physio, workouts=physio.workouts[1:]), eps)
    assert (error.value.rule, error.value.state_free) == ("ceiling", True)

# ---- the check before the search, and the weekly minimum within reach (decisions TL-16, TL-17) ----------

def test_a_full_week_with_no_room_for_a_session_is_refused_before_the_search():
    # rest fits every day but the 60-min session never fits a 45-min ceiling: the one-session rule refuses
    # every schedule, so every search names it at once and says no mode helps; brute force refuses too
    p = tiny_problem(2000, ceiling_minutes=45, num_days=7)
    check = check_state_free_rules
    with pytest.raises(NoFeasibleSchedule) as error:
        check(p)
    assert (error.value.rule, error.value.state_free, error.value.first_week) == ("one_session", True, True)
    raises_naming(p, "the one-session-per-full-week rule for the week of 2026-01-05", eps_note=False)

def test_a_minimum_above_what_the_week_can_hold_is_refused_before_the_search():
    # 180 min under a 120-min ceiling: no schedule reaches it, whatever the model allows
    p = with_rules(tiny_problem(2000, num_days=7), minimums={MON: 12})
    raises_naming(p, "the weekly minimum of 180 min for the week of 2026-01-05", eps_note=False)
    with pytest.raises(NoFeasibleSchedule, match="a higher ceiling changes it") as error:
        solve(p)
    assert (error.value.rule, error.value.state_free) == ("minimum", True)

def test_a_minimum_the_model_rules_out_is_left_to_the_search():
    check_state_free_rules(model_bound_minimum())          # durations reach 420 min: only the states refuse it
    with pytest.raises(NoFeasibleSchedule) as error:
        solve(model_bound_minimum(), "eps", ToyEps(0.5, 0.5))
    assert (error.value.rule, error.value.state_free) == ("minimum", False)

def test_needed_week_units_count_back_from_the_weeks_close():
    # a 3-hour minimum (12 units), one 60-min session (4 units) a day at most: the plan needs 4 units by Thursday,
    # 8 by Friday and 12 on Sunday; a session cap of 0 on Sunday moves each a day earlier
    p = with_rules(tiny_problem(2000, ceiling_minutes=420, num_days=7), minimums={MON: 12})
    assert needed_week_units(p) == (0, 0, 0, 0, 4, 8, 12)
    capped = with_rules(tiny_problem(2000, ceiling_minutes=420, num_days=7), minimums={MON: 12}, caps={6: {"toy": 0}})
    assert needed_week_units(capped) == (0, 0, 0, 4, 8, 12, 12)
    # a block ending on Wednesday closes its last week there; the next week's minimum counts from its own Monday
    two = with_rules(tiny_problem(2000, ceiling_minutes=420, num_days=10), minimums={MON: 4, MON + timedelta(7): 8})
    assert needed_week_units(two) == (0, 0, 0, 0, 0, 0, 4, 0, 4, 8)
    assert needed_week_units(tiny_problem(2000)) == (0, 0, 0)          # no rules: nothing needed

def test_plans_that_cannot_reach_the_minimum_are_dropped_before_the_week_closes():
    # a 2-hour minimum: by Saturday a plan needs 60 min (one session left), so Saturday's all-rest plan is gone
    # a day before the week closes; every search still agrees with brute force
    p = with_rules(tiny_problem(2000, ceiling_minutes=420, num_days=7), minimums={MON: 8})
    each_search(p)
    kept = solve(p).meta.labels_per_layer
    assert kept[5] < solve(dataclasses.replace(p, rules=None)).meta.labels_per_layer[5]
    physio, eps = physio_week({"minimums": {date(2027, 1, 4): 12}})
    assert solve_batch(physio, eps).meta.labels_per_layer == solve(physio, "eps", eps).meta.labels_per_layer

def test_message_names_the_model():
    heavy = ToyWorkout("heavy", 15, gain=1, load=11)          # over the toy's fatigue cap of 10
    raises_naming(dataclasses.replace(tiny_problem(2000), workouts=(heavy,)), "the athlete model's feasibility")

def test_message_names_the_one_session_rule():
    # the block's first week: every mode has only the partial plan that rests from the start, so no mode can help
    raises_naming(tiny_problem(2000, ceiling_minutes=45, num_days=7),
                  "the one-session-per-full-week rule for the week of 2026-01-05", eps_note=False)

def test_the_one_session_message_suggests_exact_mode_only_after_the_first_week():
    # after the first week, eps merging may have dropped a fitter partial plan whose cap or state let it train
    cause, day = "the one-session-per-full-week rule for the week of 2026-01-12", date(2026, 1, 18)
    assert "exact mode" in empty_layer_message(cause, day, True, "one_session")
    first = empty_layer_message(cause, day, True, "one_session", first_week=True)
    assert "exact mode" not in first and "no eps or mode changes it" in first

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
        limit = max(0.45 * p.model.chronic_weekly_minutes(state), 180)
        assert w.duration_min == 0 or week + w.duration_min <= limit
        capped = capped or week + 60 > limit                               # a bike session would be refused
        week += w.duration_min
        state = p.model.step(state, p.start_date + timedelta(days=d), w).next_state
    assert week >= 180 and capped                                          # the minimum held, the cap bit

def test_array_search_names_the_same_rule():
    # a 45-min minimum and a cap of 0 × chronic: raised to 45 min, too little for the only session (60 min)
    p, eps = physio_week({"minimums": {date(2027, 1, 4): 3}, "fractions": {d: 0.0 for d in range(7)}})
    p = dataclasses.replace(p, workouts=p.workouts[:2])                    # rest, bike_easy_60
    with pytest.raises(NoFeasibleSchedule) as ref:
        solve(p, "eps", eps)
    with pytest.raises(NoFeasibleSchedule) as got:
        solve_batch(p, eps)
    assert str(got.value) == str(ref.value)
    assert "weekly minimum of 45 min for the week of 2027-01-04 (the taper cap refused" in str(got.value)
    assert "a higher ceiling changes it" in str(got.value) and "exact mode (or a finer eps)" in str(got.value)

def test_a_detrained_state_can_still_meet_a_taper_weeks_minimum():
    # no fitness: 0 chronic minutes, so 0.5 of them would cap the week at 0, under its 180-min minimum;
    # the cap is raised to the minimum, and both searches meet it
    p, eps = physio_week({"minimums": {date(2027, 1, 4): 12}, "fractions": {d: 0.5 for d in range(7)}})
    m = p.model
    detrained = (0.0,) * (len(m.sports) + len(m.components))
    p = dataclasses.replace(p, initial_state=detrained)
    assert m.chronic_weekly_minutes(detrained) == 0
    got, ref = solve_batch(p, eps), solve(p, "eps", eps)
    assert (got.schedule, got.meta.labels_per_layer) == (ref.schedule, ref.meta.labels_per_layer)
    minutes = {w.id: w.duration_min for w in p.workouts}
    assert sum(minutes[w] for w in got.schedule) == 180                    # exactly the minimum: the cap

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
