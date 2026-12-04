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


def test_a_beginner_plans_without_a_minimum(plans):
    """Measured with the rules: 0.75, 3, 3.5, 6.5, 5.75, 6.75, 5, 5, 9, 8.75, 9.25, 8.5, 10, 9.25, 7 and 4 hours;
    102 hours, every sport (swim 26.75 h, bike 32.75, run 31, brick 11.5), the longest session of the final 10 days
    a 120-min ride; predicted 7:15:42 (26142.4 s) against a starting estimate of 7:51:02; largest ratio 1.496, two
    days at the cap. With the 1 % pick: 74.25 hours, 7:20:02 (26402.0 s). Without the rules:
    89.75 hours, the race week 0.75 h after a 9.75 h week with a 150-min brick and a 180-min ride in the final 10
    days, predicted 7:16:30 (26189.9 s)."""
    result, problem, _ = plans["beginner"]
    assert problem.rules.min_week_units == {}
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
    (TRIATHLETE_28H, 1080, 1140, 286.5),
    (RUNNER_24H, 960, 975, 245.25),
], ids=["70.3 at 28 h", "marathon at 24 h"])
def test_a_minimum_the_start_cannot_reach_is_lowered_in_week_one(body, first, minimum, hours):
    """Starting fatigue near the model's caps (the triathlete's overall 1175 against 900; the runner's legs 905
    against 800) forces rest on the first days, so week 1 cannot reach 0.67 x the recent hours (1140 and 975 min).
    Week 1's minimum is lowered to what a feasible schedule from the start reaches (decision TL-9); before that there
    was no plan. Measured with the pick tolerance at 0: 286.5 h (18, then 19 h a week, 11.75 and 9.75 in the taper,
    predicted 5:45:59, 20758.6 s) and 245.25 h (16, then 16.25 h a week, 4:15:22, 15322.0 s), at about 2 s and 0.3 s;
    with the 1 % pick (TL-9's measurement) 286 h and 5:47:56 (20876.3 s), the runner's plan the same."""
    result, problem, model = _plan(body)
    check_rules(result, problem, model)
    assert problem.rules.min_week_units[date(2027, 1, 4)] * 15 == first
    assert problem.rules.min_week_units[date(2027, 1, 11)] * 15 == minimum
    assert sum(d.duration_min for d in result.days) / 60 == hours


# Athletes with little or no fitness in the race's sports inside a capped taper week (final review C1). The cap is a
# fraction of chronic minutes that are near 0 here, so before the cap floor (decision TL-11) no session fit under it:
# the first three had no plan, the 10 km ones a plan of rest days only. Measured 2026-12-05 with the floor, production
# configuration, ε scale 2 (without the rules, from the review: 10 h and 5.25 h; 7 h and 1.5 h; eight 30-min weeks;
# 3.5 to 5.5 h).
TEN_K = {"goal_event_id": "synthetic-10k", "goal_time_seconds": 2700, "gender": "F", "age_group": "35-39",
         "benchmarks": {"run": {"ten_k_seconds": 3000}}, "weekly_hours_ceiling": 8, "race_date": "2027-04-25"}
TAPER_ONLY = {
    # 0 recent hours, a 70.3 two weeks away: one 30-min session (week 1), 28264.2 s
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


@pytest.mark.parametrize("start", ["2027-04-18", "2027-04-19"])
def test_a_10_km_in_a_week_at_1_hour_trains_in_exact_mode(start):
    """At 1 h of running the cap floor lets a session in (the exact search's plan: a 30-min run on the first day of
    the race step, 3169.0 s from Monday; from Sunday a 60-min threshold run and a 30-min run, 3156.5 s), but ε scale
    2 still returns rest only (3173.8 and 3175.4 s): with one session allowed, the cheapest label of each box is the
    latest session, which is slower than resting. That is ε-mode under-training (decision M3-16), not the cap."""
    result, problem, model = _plan(TEN_K | {"block_start_date": start,
                                            "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 1}})
    exact = solve(problem, "exact")
    assert any(w != "rest" for w in exact.schedule)
    assert exact.predicted_seconds < result.predicted_finish_seconds
