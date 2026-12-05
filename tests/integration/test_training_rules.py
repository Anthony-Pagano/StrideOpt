"""The training-load rules on five athletes (design `docs/superpowers/specs/2026-12-04-training-load-rules-design.md`,
"Test cases"), planned as the API plans them: production configuration, ε scale 2.

Every plan is replayed and checked against every rule (`check_rules`), so a case passes only if the search
honoured the weekly minimum, the taper caps, the late session caps, the ceiling and the acute:chronic limit. The
numbers in the comments were measured on 2026-12-05 with the rules and the production pick tolerance of 0 (decision
TL-10; "with the 1 % pick" and "without the rules", `rules=None`, are the 2026-12-04 measurements of TL-8); they
move with any placeholder in physio_v1.yaml, so they are reported, not pinned, except where a case asserts them.
The profiles and the ratio replay live in `benchmarks/load_rules.py`, shared with the benchmark report's section 6.
"""
from datetime import date

import pytest

from benchmarks.load_rules import BEGINNER, CASES, IMPOSSIBLE, MARATHON, RUNNER_24H, TRIATHLETE_28H, plan_case
from benchmarks.load_rules import max_ratios as _max_ratios
from optimiser.config.loader import Config, load_config
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.planning.result import PlanResult
from optimiser.search.dp import solve
from optimiser.search.problem import monday_of, taper_weeks
from physio_fixtures import fixture_db_path


def _plan(body: dict, config: Config | None = None) -> tuple[PlanResult, object, PhysioModelV1]:
    """The plan as the API makes it (production configuration, ε scale 2), with the search problem and model it
    was made from."""
    return plan_case(body, fixture_db_path(), config)


@pytest.fixture(scope="module")
def plans() -> dict:
    """Each case planned once (about 25 s in all)."""
    return {name: _plan(body) for name, body in CASES.items()}


def max_ratios(problem, model: PhysioModelV1, result: PlanResult) -> list[float]:
    """The largest acute:chronic ratio over the fatigue components, for each day of the plan (spec §6.3)."""
    return _max_ratios(problem, model, result, load_config())


def weekly_minutes(result: PlanResult) -> dict[date, int]:
    return {w.week_start: w.minutes_used for w in result.weekly_summary}


def check_rules(result: PlanResult, problem, model: PhysioModelV1) -> None:
    """Replay the plan and check every plan rule of spec §7.2 on it."""
    rules, by_id = problem.rules, {w.id: w for w in problem.workouts}
    state, used, monday = problem.initial_state, 0, None
    for d, day in enumerate(result.days):
        workout = by_id[day.workout_id]
        if monday_of(day.date) != monday:
            monday, used = monday_of(day.date), 0
        caps = rules.session_cap_minutes[d]
        assert caps is None or workout.duration_min <= caps.get(workout.sport, workout.duration_min), (day, caps)
        used += workout.duration_min
        assert used <= problem.ceiling_minutes, day
        fraction = rules.week_cap_fraction[d]
        if fraction is not None and workout.duration_min > 0:
            floor = 15 * max(rules.min_week_units.get(monday, 0), rules.week_cap_floor_units.get(monday, 0))
            assert used <= max(fraction * model.chronic_weekly_minutes(state), floor), (day, used)
        step = model.step(state, day.date, workout)
        assert step.feasible, day                       # the model's limits, the acute:chronic ratio among them
        state = step.next_state
    for monday, minutes in weekly_minutes(result).items():
        assert minutes >= 15 * rules.min_week_units.get(monday, 0), (monday, minutes)


def hours(result: PlanResult) -> list[float]:
    return [m / 60 for m in weekly_minutes(result).values()]


@pytest.mark.parametrize("name", ["marathon", "beginner", "70.3", "impossible", "high volume"])
def test_every_plan_keeps_every_rule(plans, name):
    check_rules(*plans[name])


def test_the_marathon_keeps_its_weeks_tapers_in_two_steps_and_runs_short_late(plans):
    """Measured weekly hours with the rules: 2.75 (five weeks, the minimum of 0.67 x 4 h, rounded up to 165 min),
    6.25, 4, 4.5, 4.25, 4.5, 4.25, 4.5, 4.25, 5, then 3 (step-down) and 1.75 (race week); 2 sessions a week for five
    weeks, then 6-7; 60 hours; the longest run of the final 10 days 60 min; predicted 3:55:18 (14117.6 s), not
    qualified; largest daily acute:chronic ratio 1.498, one day at the cap (ratio >= 0.99 x 1.5). The same plan as
    with the 1 % pick. Without the rules: 0.5, 7, 4.5, 4, 4, 3.5, 0.5, 6.5, 4.25, 0.5, 6.75, 6, 6.75, 7, 4, 7.25; 73 hours;
    five runs of 90-120 min in the final 10 days; predicted 3:54:52 (14091.6 s)."""
    result, problem, _ = plans["marathon"]
    weekly = hours(result)
    taper = taper_weeks(problem.start_date, date(2027, 4, 25), 2)
    assert [(w.monday, w.race_step) for w in taper] == [(date(2027, 4, 12), False), (date(2027, 4, 19), True)]
    fractions = problem.rules.week_cap_fraction                 # the plan's own caps: step-down, then race step
    assert fractions[-13:-6] == (0.8,) * 7
    assert fractions[-6:] == pytest.approx((0.5 * 6 / 7,) * 6) and fractions[-14] is None
    assert min(weekly[:-2]) >= 2.75
    assert weekly[-1] < weekly[-2] < max(weekly[:-2])
    assert max((d.duration_min for d in result.days[-10:] if d.sport == "run"), default=0) <= 90


def test_a_beginner_has_a_minimum_only_in_the_taper(plans):
    """Measured with the rules: 0.75, 3, 3.5, 6.5, 5.75, 6.75, 5, 5, 9, 8.75, 9.25, 8.5, 10, 9.25, 7 and 4 hours;
    102 hours, every sport (swim 26.75 h, bike 32.75, run 31, brick 11.5), the longest session of the final 10 days
    a 120-min ride; predicted 7:15:42 (26142.4 s) against a starting estimate of 7:51:02; largest ratio 1.496, two
    days at the cap. With the 1 % pick: 74.25 hours, 7:20:02 (26402.0 s). Without the rules:
    89.75 hours, the race week 0.75 h after a 9.75 h week with a 150-min brick and a 180-min ride in the final 10
    days, predicted 7:16:30 (26189.9 s)."""
    result, problem, _ = plans["beginner"]
    # no minimum outside the taper; each taper week asks for one shortest session (decision TL-15)
    assert problem.rules.min_week_units == problem.rules.week_cap_floor_units == {date(2027, 4, 12): 2,
                                                                                  date(2027, 4, 19): 2}
    assert sum(d.duration_min for d in result.days) > 0
    assert result.predicted_finish_seconds < result.baseline_finish_seconds


def test_the_16_week_70_3_has_no_near_empty_early_weeks(plans):
    """Measured with the rules: 5.5, 5.5, 5.5, 5.75, 5.5, 5.5, 5.5 (the minimum, 0.67 x 8 h -> 330 min), 6.5, 9,
    8.25, 8.5, 9.75, 9.75, 10, then 8.5 (step-down) and 4.5 (race week); 113.5 hours; the longest session of the
    final 10 days a 120-min ride; predicted 5:28:04 (19683.6 s); largest ratio 1.493, three days at the cap. The
    first seven weeks are cycling (and 1 h of running in week 2); swimming starts in week 8 (2.25, 3, 1, 0.5 h, none
    in weeks 12-14, then 3.75 and 0.5): the sports are still unbalanced, the trigger for phase 2 (per-sport rules).
    With the 1 % pick: 101 hours, 5:31:00 (19859.7 s). Without the rules: 0.5, 3.25, 4.5, 8.5, 6.25, 0.75, then
    5.5-10 h, 0 in race week, 106.75 hours, predicted 5:29:01 (19741.2 s)."""
    result, _, _ = plans["70.3"]
    weekly = hours(result)
    assert min(weekly[:14]) >= 5.5
    assert weekly[-1] < weekly[-2] < max(weekly[:14])


def test_an_impossible_goal_picks_the_fastest_plan_and_the_1_percent_pick_a_cheaper_one(plans):
    """Production (pick tolerance 0, decision TL-10) picks the strictly fastest plan: 1:58:07 (7087.0 s) at a cost of
    2.539. The pick mechanism at 1 % (the phase 2 value, TL-8) takes 1:58:11 (7090.9 s) at 2.530. Both train 2.5 h a
    week (the minimum) for eleven weeks, then 1.5 and 0.5; 29.5 hours. No day reaches the 1.5 limit (largest ratio
    1.024). Without the rules: 0.5 h a week for nine weeks, then 3.5, 5.75, 3.5 and an empty race week, predicted
    1:58:22 (7101.7 s)."""
    result, problem, model = plans["impossible"]
    assert problem.rules.pick_tolerance == 0
    within, _, _ = _plan(IMPOSSIBLE, load_config().with_values({"pick_tolerance": 0.01}))
    assert not result.qualified and not within.qualified
    # production: no plan of the search is faster; the 1 % pick gives up a little time for a lower cost
    assert result.predicted_finish_seconds < within.predicted_finish_seconds <= result.predicted_finish_seconds * 1.01
    assert within.total_fatigue_cost < result.total_fatigue_cost
    assert max(max_ratios(problem, model, result)) <= 1.5


def test_a_high_volume_athlete_meets_the_capped_minimum_and_the_ratio_in_week_one(plans):
    """16 recent hours against a 10-hour ceiling: the minimum of 0.67 x 16 h is capped at the ceiling, so every
    full week before the taper is exactly 10 h. Measured: week 1 at 10 h with a largest ratio of 1.004; 153.75
    hours, 8.25 and 5.5 h in the taper, the longest session of the final 10 days a 90-min brick; predicted 5:37:13
    (20232.7 s); largest ratio 1.489, one day at the cap. Cycling only for five weeks, swimming from week 6, running
    from week 10. With the 1 % pick: 152 hours, 6.5 and 5.5 h in the taper, 5:40:19 (20418.7 s), cycling only until
    race week. Without the rules:
    0.75 and 0.5 h in the first two weeks, 131.75 hours, predicted 5:36:59 (20218.6 s)."""
    result, problem, model = plans["high volume"]
    ceiling_units = problem.ceiling_minutes // 15
    assert problem.rules.min_week_units[date(2027, 1, 4)] == ceiling_units
    assert weekly_minutes(result)[date(2027, 1, 4)] == 600
    assert max(max_ratios(problem, model, result)[:7]) <= 1.5


@pytest.mark.parametrize("body, first, minimum, hours", [
    (TRIATHLETE_28H, 1080, 1140, 291.0),
    (RUNNER_24H, 960, 975, 245.25),
], ids=["70.3 at 28 h", "marathon at 24 h"])
def test_a_minimum_the_start_cannot_reach_is_lowered_in_week_one(body, first, minimum, hours):
    """Starting fatigue near the model's caps (the triathlete's overall 1175 against 900; the runner's legs 905
    against 800) forces rest on the first days, so week 1 cannot reach 0.67 x the recent hours (1140 and 975 min).
    Week 1's minimum is lowered to what a feasible schedule from the start reaches (decision TL-9); before that there
    was no plan. Measured with the pick tolerance at 0: 286.5 h (18, then 19 h a week, 11.75 and 9.75 in the taper,
    predicted 5:45:59, 20758.6 s) and 245.25 h (16, then 16.25 h a week, 4:15:22, 15322.0 s), at about 2 s and 0.3 s;
    with the 1 % pick (TL-9's measurement) 286 h and 5:47:56 (20876.3 s), the runner's plan the same. With the second,
    fittest run (2026-12-06) the triathlete's plan has 291 h (it was 286.5 h from the cheapest-per-box search alone)."""
    result, problem, model = _plan(body)
    check_rules(result, problem, model)
    assert problem.rules.min_week_units[date(2027, 1, 4)] * 15 == first
    assert problem.rules.min_week_units[date(2027, 1, 11)] * 15 == minimum
    assert sum(d.duration_min for d in result.days) / 60 == hours


# Athletes with little or no fitness in the race's sports inside a capped taper week (final review C1). The cap is a
# fraction of chronic minutes that are near 0 here, so before the cap floor (decision TL-11) no session fit under it:
# the first three had no plan, the 10 km ones a plan of rest days only. Measured 2026-12-05 with the floor, production
# configuration, ε scale 2 (without the rules, from the review: 10 h and 5.25 h; 7 h and 1.5 h; eight 30-min weeks;
# 3.5 to 5.5 h). The below-floor taper minimum (TL-15) changed only the first plan; the 1-hour ceiling's 2-day
# fragment before the Wednesday race has no minimum (one session is above its 17-min share of the ceiling).
TEN_K = {"goal_event_id": "synthetic-10k", "goal_time_seconds": 2700, "gender": "F", "age_group": "35-39",
         "benchmarks": {"run": {"ten_k_seconds": 3000}}, "weekly_hours_ceiling": 8, "race_date": "2027-04-25"}
TAPER_ONLY = {
    # 0 recent hours, a 70.3 two weeks away: a 30-min run in each taper week (the step-down week's Sunday and race
    # eve), 28269.8 s; one 30-min run (28264.2 s) before the below-floor taper minimum (TL-15), two 30-min swims in
    # exact mode (28233.5 s, final re-review)
    "70.3 beginner, 2 weeks": BEGINNER | {"block_start_date": "2027-04-12", "race_date": "2027-04-25"},
    # bike 6 h, run 0 h, a marathon two weeks away: 30 min a week, 15305.2 s
    "cyclist, marathon in 2 weeks": MARATHON | {"block_start_date": "2027-04-12", "race_date": "2027-04-25",
                                                "recent_weekly_hours": {"swim": 0, "bike": 6, "run": 0}},
    # 1 h of running against a 1-hour ceiling, a Wednesday 10 km 8 weeks away: 30 min a week in the seven full
    # weeks, 3.5 h, 3208.8 s
    "10 km on a Wednesday, 1-hour ceiling": TEN_K | {
        "block_start_date": "2027-02-24", "race_date": "2027-04-21", "weekly_hours_ceiling": 1,
        "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 1}},
    # a 10 km in 7 or 6 days at 0 or 0.5 h of running: one 30-min run each (3288.1 s; 3221.8 and 3220.8 s)
    **{f"10 km in {7 if start.endswith('18') else 6} days at {h} h": TEN_K | {
        "block_start_date": start, "recent_weekly_hours": {"swim": 0, "bike": 0, "run": h}}
       for start in ("2027-04-18", "2027-04-19") for h in (0, 0.5)},
}


@pytest.mark.parametrize("name", list(TAPER_ONLY))
def test_a_capped_taper_week_always_has_room_for_a_session(name):
    result, problem, model = _plan(TAPER_ONLY[name])
    check_rules(result, problem, model)
    assert any(d.duration_min > 0 for d in result.days)
    shortest = min(w.duration_min for w in problem.workouts if w.duration_min > 0)
    floors = problem.rules.week_cap_floor_units
    assert floors and all(15 * units == shortest for units in floors.values())       # one shortest session (30 min)


# Low-volume athletes on short blocks, under the beginner floor (decision TL-15): before the below-floor taper
# minimum each of these production plans was rest only, though the same ε search without the rules trained, and so
# does exact mode. One case per event or more; the half marathon has an unreached 1:40 goal (with the marathon's 3:30,
# as in the final re-review's sweep, every plan reaches the goal and the cheapest, rest, is the right pick, §7.5).
# Measured 2026-12-05 (production, ε scale 2), before -> after, predicted finish: 10 km 7 days out 3175.4 -> 3176.5 s
# and 6 days out 3173.8 -> 3175.0 s (exact mode 3156.5 and 3169.0 s); half marathon 6861.6 -> 6863.9 s; marathon
# 14825.7 -> 14830.6 s (exact 14777.6 s) and on a Wednesday 14662.0 -> 14667.5 s (two 30-min runs, the Sunday and
# race eve, one per calendar week of the race step); 70.3 beginner 28261.9 -> 28267.7 s (exact 28234.2 s, two 30-min
# swims). Each other plan is one 30-min run on race eve, which by the model is slower than resting: exact mode
# trains earlier in the week and is faster than rest, but ε merging keeps the latest session (M3-16, TL-15). Since
# only race eve alone is exempt (TL-13), the marathon and the 70.3 beginner from Sunday 18 April also have a minimum
# in that Sunday's 1-day step-down week: a 30-min run on the Sunday and one on race eve, 14805.9 s and 28269.8 s.
SHORT_BLOCKS = {
    "10 km in 7 days at 1 h": TEN_K | {"block_start_date": "2027-04-18",
                                       "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 1}},
    "10 km in 6 days at 1 h": TEN_K | {"block_start_date": "2027-04-19",
                                       "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 1}},
    "half marathon in 7 days at 1 h": MARATHON | {
        "goal_event_id": "synthetic-half-marathon", "goal_time_seconds": 6000, "block_start_date": "2027-04-18",
        "race_date": "2027-04-25", "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 1}},
    "marathon in 7 days at 1 h": MARATHON | {"block_start_date": "2027-04-18", "race_date": "2027-04-25",
                                             "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 1}},
    "marathon on a Wednesday in 7 days at 1.5 h": MARATHON | {
        "block_start_date": "2027-04-14", "race_date": "2027-04-21",
        "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 1.5}},
    "70.3 beginner in 7 days": BEGINNER | {"block_start_date": "2027-04-18", "race_date": "2027-04-25"},
}


@pytest.mark.parametrize("name", list(SHORT_BLOCKS))
def test_a_low_volume_athlete_trains_in_every_taper_week_of_a_short_block(name):
    """Every taper week but race eve alone asks for one shortest session below the beginner floor, so the production
    plan (ε scale 2) is not all rest and each such week trains."""
    result, problem, model = _plan(SHORT_BLOCKS[name])
    check_rules(result, problem, model)
    assert any(d.duration_min > 0 for d in result.days)
    race_eve = result.days[-1].date
    for monday, floor in problem.rules.week_cap_floor_units.items():           # the taper weeks
        if [d.date for d in result.days if monday_of(d.date) == monday] != [race_eve]:
            assert problem.rules.min_week_units[monday] == floor
            assert weekly_minutes(result)[monday] > 0


# Athletes at or above the beginner floor racing on a Tuesday (the owner's decision of 2026-12-05, TL-13): race eve
# is race week's 1-day fragment and has no minimum, though the cap floor still allows a session there if the
# optimiser predicts a gain. Measured 2026-12-05 (production, ε scale 2), before -> after the decision: the 10 km at
# 3 h 3074.4 -> 3073.4 s (a 30-min run on race eve dropped; exact mode 3066.8 -> 3062.6 s), the 70.3 at 5 h
# 20340.5 -> 20321.4 s, the marathon at 2 h 14552.4 -> 14537.9 s; each had a forced race-eve session before.
TUESDAY_RACES = {
    "10 km at 3 h": TEN_K | {"race_date": "2027-04-20", "block_start_date": "2027-04-13",
                             "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 3}},
    "70.3 at 5 h": CASES["70.3"] | {"race_date": "2027-04-20", "block_start_date": "2027-04-13",
                                    "recent_weekly_hours": {"swim": 1, "bike": 2.5, "run": 1.5}},
    "marathon at 2 h": MARATHON | {"race_date": "2027-04-20", "block_start_date": "2027-04-13",
                                   "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 2}},
}


@pytest.mark.parametrize("name", list(TUESDAY_RACES))
def test_race_eve_has_no_minimum_at_or_above_the_beginner_floor(name):
    result, problem, model = _plan(TUESDAY_RACES[name])
    check_rules(result, problem, model)
    race_eve = date(2027, 4, 19)                                       # race week's Monday, its only block day
    assert problem.rules.min_week_units.get(race_eve, 0) == 0
    assert problem.rules.week_cap_floor_units[race_eve] > 0           # a session there stays allowed
    assert problem.rules.min_week_units[date(2027, 4, 12)] > 0        # the race step's full week keeps its minimum
    assert any(d.duration_min > 0 for d in result.days)


def test_a_runner_from_zero_trains_every_full_week():
    """The spike (design "The spike"): a runner with no recent training and a 15 h ceiling, whose goal the cheapest
    search cannot reach, got 1-3 runs a week and 13,931.1 s from the cheapest-per-box search alone; the second,
    fittest run trains 6-7 runs every full week before the taper."""
    body = {"goal_event_id": "synthetic-marathon", "goal_time_seconds": 12600, "block_start_date": "2027-01-04",
            "race_date": "2027-04-25", "weekly_hours_ceiling": 15, "gender": "M", "age_group": "30-34",
            "benchmarks": {"run": {"ten_k_seconds": 2820}}, "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0}}
    result, problem, _ = _plan(body)
    taper = {w.monday for w in taper_weeks(problem.start_date, date(2027, 4, 25), 2)}
    sessions: dict[date, int] = {}
    for day in result.days:
        monday = monday_of(day.date)
        sessions[monday] = sessions.get(monday, 0) + (day.duration_min > 0)
    full = [m for m in sessions if m not in taper and m >= problem.start_date]
    assert len(full) >= 12
    assert all(sessions[m] >= 3 for m in full), sessions
    assert result.predicted_finish_seconds < 13931.1
