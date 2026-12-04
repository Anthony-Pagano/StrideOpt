"""The training-load rules on five athletes (design `docs/superpowers/specs/2026-12-04-training-load-rules-design.md`,
"Test cases"), planned as the API plans them: production configuration, ε scale 2.

Every plan is replayed and checked against every rule (`check_rules`), so a case passes only if the search
honoured the weekly minimum, the taper caps, the late session caps, the ceiling and the acute:chronic limit. The
numbers in the comments were measured on 2026-12-04 with the rules (and, for comparison, with `rules=None`, the
search before them); they move with any placeholder in physio_v1.yaml, so they are reported, not pinned, except
where a case asserts them.
"""
import json
from datetime import date

import pytest
from sqlalchemy.orm import Session

from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import Config, load_config
from optimiser.events.db import open_db
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.planning.plan import build_problem, make_plan
from optimiser.planning.result import PlanResult
from optimiser.profile.prepare import prepare_inputs
from optimiser.profile.schema import Profile
from optimiser.search.problem import monday_of, taper_weeks
from physio_fixtures import EXAMPLE_PROFILE, fixture_db_path

API_EPS_SCALE = 2.0
EXAMPLE = json.loads(EXAMPLE_PROFILE.read_text())

# The owner's 3:30 marathon test: the owner's own profile is not in the repository, so this is a recreational runner
# like it (10 km in 47:00, 4 h of running a week, a 16-week block, an 8-hour ceiling).
MARATHON = {"goal_event_id": "synthetic-marathon", "goal_time_seconds": 12600, "block_start_date": "2027-01-04",
            "race_date": "2027-04-25", "weekly_hours_ceiling": 8, "gender": "M", "age_group": "30-34",
            "benchmarks": {"run": {"ten_k_seconds": 2820}}, "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 4}}
# A beginner: no recent training in any sport and only a 30:00 5 km, before the 16-week 70.3.
BEGINNER = EXAMPLE | {"goal_time_seconds": 21600, "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0},
                      "benchmarks": {"bike": None, "swim": None, "run": {"five_k_seconds": 1800}}}
# An impossible goal: a 50:00 10 km runner aiming at a 1:20:00 half marathon on a Wednesday (one taper step, split
# across two calendar weeks).
IMPOSSIBLE = {"goal_event_id": "synthetic-half-marathon", "goal_time_seconds": 4800, "block_start_date": "2027-01-25",
              "race_date": "2027-04-21", "weekly_hours_ceiling": 7, "gender": "F", "age_group": "35-39",
              "benchmarks": {"run": {"ten_k_seconds": 3000}}, "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 3.5}}
# A high-volume athlete: 16 recent hours against the example's 10-hour ceiling (0.67 x 16 h = 10.7 h).
HIGH_VOLUME = EXAMPLE | {"recent_weekly_hours": {"swim": 3, "bike": 9, "run": 4}}
# Athletes whose starting fatigue is too high to train their minimum in week 1, at the live site's 20-hour cap.
TRIATHLETE_28H = EXAMPLE | {"recent_weekly_hours": {"swim": 5, "bike": 15, "run": 8}, "weekly_hours_ceiling": 20}
RUNNER_24H = MARATHON | {"recent_weekly_hours": {"swim": 0, "bike": 0, "run": 24}, "weekly_hours_ceiling": 20}


def _plan(body: dict, config: Config | None = None) -> tuple[PlanResult, object, PhysioModelV1]:
    """The plan as the API makes it, with the search problem and model it was made from."""
    config = config or load_config()
    catalogue = load_catalogue()
    engine = open_db(fixture_db_path(), create=False)
    try:
        with Session(engine) as session:
            profile = Profile.model_validate(body)
            result = make_plan(profile, session, config, catalogue, eps_scale=API_EPS_SCALE)
            inputs = prepare_inputs(profile, session, config, catalogue)
    finally:
        engine.dispose()
    model = PhysioModelV1(inputs, config)
    return result, build_problem(inputs, model, config), model


@pytest.fixture(scope="module")
def plans() -> dict:
    """Each case planned once (about 25 s in all)."""
    return {name: _plan(body) for name, body in (("marathon", MARATHON), ("beginner", BEGINNER), ("70.3", EXAMPLE),
                                                ("impossible", IMPOSSIBLE), ("high volume", HIGH_VOLUME))}


def weekly_minutes(result: PlanResult) -> dict[date, int]:
    return {w.week_start: w.minutes_used for w in result.weekly_summary}


def max_ratios(problem, model: PhysioModelV1, result: PlanResult) -> list[float]:
    """The largest acute:chronic ratio over the fatigue components, for each day of the plan (spec §6.3)."""
    by_id = {w.id: w for w in problem.workouts}
    floors = [load_config().value("acwr_floor")[c] for c in model.components]
    n, state, out = len(model.sports), model.initial_state(), []
    for day in result.days:
        steady = model.chronic.steady_fatigue(state[:n])
        state = model.step(state, day.date, by_id[day.workout_id]).next_state
        out.append(max(x / max(s, f) for x, s, f in zip(state[n:], steady, floors)))
    return out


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
            minimum = 15 * rules.min_week_units.get(monday, 0)
            assert used <= max(fraction * model.chronic_weekly_minutes(state), minimum), (day, used)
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
    qualified. Without the rules: 0.5, 7, 4.5, 4, 4, 3.5, 0.5, 6.5, 4.25, 0.5, 6.75, 6, 6.75, 7, 4, 7.25; 73 hours;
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
    assert max(d.duration_min for d in result.days[-10:] if d.sport == "run") <= 90


def test_a_beginner_plans_without_a_minimum(plans):
    """Measured with the rules: 0.75, 0.75, 3, 3, 1.5, 1.25, 8.25, 6.75, 6, 5.25, 9.25, 6.75, 8.75, 7.5, 4 and 1.5
    hours; 74.25 hours; predicted 7:20:02 (26402.0 s) against a starting estimate of 7:51:02. Without the rules:
    89.75 hours, the race week 0.75 h after a 9.75 h week with a 150-min brick and a 180-min ride in the final 10
    days, predicted 7:16:30 (26189.9 s)."""
    result, problem, _ = plans["beginner"]
    assert problem.rules.min_week_units == {}
    assert sum(d.duration_min for d in result.days) > 0
    assert result.predicted_finish_seconds < result.baseline_finish_seconds


def test_the_16_week_70_3_has_no_near_empty_early_weeks(plans):
    """Measured with the rules: 5.5 h in each of the first ten weeks (the minimum, 0.67 x 8 h -> 330 min), then
    10, 8, 9.25, 9, 6.25 (step-down) and 3.5 (race week); 101 hours; predicted 5:31:00 (19859.7 s). The first ten
    weeks are mostly cycling (all 5.5 h of weeks 1 and 3) and running; swimming appears in week 4 (0.75 h) and
    weeks 13-15 (2.25, 3, 2.5 h): swimming is still crammed late, the trigger for phase 2 (per-sport rules). Without the rules: 0.5, 3.25, 4.5, 8.5, 6.25, 0.75, then 5.5-10 h, 0 in race week, 106.75 hours,
    predicted 5:29:01 (19741.2 s)."""
    result, _, _ = plans["70.3"]
    weekly = hours(result)
    assert min(weekly[:14]) >= 5.5
    assert weekly[-1] < weekly[-2] < max(weekly[:14])


def test_an_impossible_goal_picks_a_cheaper_plan_within_one_percent(plans):
    """Measured: the pick predicts 1:58:11 (7090.9 s) at a cost of 2.530; the strictly fastest plan (pick tolerance
    0) 1:58:07 (7087.0 s) at 2.539. Both train 2.5 h a week (the minimum) for eleven weeks, then 1.5 and 0.5. No
    week reaches the 1.5 limit (largest ratio 1.024). Without the rules: 0.5 h a week for nine weeks, then 3.5,
    5.75, 3.5 and an empty race week, predicted 1:58:22 (7101.7 s)."""
    result, problem, model = plans["impossible"]
    fastest, _, _ = _plan(IMPOSSIBLE, load_config().with_values({"pick_tolerance": 0.0}))
    assert not result.qualified and not fastest.qualified
    assert fastest.predicted_finish_seconds <= result.predicted_finish_seconds
    assert result.predicted_finish_seconds <= fastest.predicted_finish_seconds * 1.01
    # the pick is not the strictly fastest plan: it gives up a little time for a lower cost
    assert result.predicted_finish_seconds > fastest.predicted_finish_seconds
    assert result.total_fatigue_cost < fastest.total_fatigue_cost
    assert max(max_ratios(problem, model, result)) <= 1.5


def test_a_high_volume_athlete_meets_the_capped_minimum_and_the_ratio_in_week_one(plans):
    """16 recent hours against a 10-hour ceiling: the minimum of 0.67 x 16 h is capped at the ceiling, so every
    full week before the taper is exactly 10 h. Measured: week 1 at 10 h with a largest ratio of 1.004; 152 hours,
    6.5 and 5.5 h in the taper; predicted 5:40:19 (20418.7 s), cycling only until race week. Without the rules:
    0.75 and 0.5 h in the first two weeks, 131.75 hours, predicted 5:36:59 (20218.6 s)."""
    result, problem, model = plans["high volume"]
    ceiling_units = problem.ceiling_minutes // 15
    assert problem.rules.min_week_units[date(2027, 1, 4)] == ceiling_units
    assert weekly_minutes(result)[date(2027, 1, 4)] == 600
    assert max(max_ratios(problem, model, result)[:7]) <= 1.5


@pytest.mark.parametrize("body, first, minimum, hours", [
    (TRIATHLETE_28H, 1080, 1140, 286.0),
    (RUNNER_24H, 960, 975, 245.25),
], ids=["70.3 at 28 h", "marathon at 24 h"])
def test_a_minimum_the_start_cannot_reach_is_lowered_in_week_one(body, first, minimum, hours):
    """Starting fatigue near the model's caps (the triathlete's overall 1175 against 900; the runner's legs 905
    against 800) forces rest on the first days, so week 1 cannot reach 0.67 x the recent hours (1140 and 975 min).
    Week 1's minimum is lowered to what a feasible schedule from the start reaches (decision TL-9); before that there
    was no plan. Measured: 286 h (18, then 19 h a week, predicted 5:47:56, 20876.3 s) and 245.25 h (16, then 16.25 h
    a week, 4:15:22, 15322.0 s), at about 3 s and 0.5 s."""
    result, problem, model = _plan(body)
    check_rules(result, problem, model)
    assert problem.rules.min_week_units[date(2027, 1, 4)] * 15 == first
    assert problem.rules.min_week_units[date(2027, 1, 11)] * 15 == minimum
    assert sum(d.duration_min for d in result.days) / 60 == hours
