"""The week rules `build_problem` fills in from config and the profile (spec §7.2.1)."""
import dataclasses
from datetime import date, timedelta

import pytest

from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import ConfigError, load_config
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.planning.plan import build_problem
from optimiser.planning.plan import week_rules as engine_week_rules
from physio_fixtures import physio_inputs

CAT = load_catalogue()
TRI_CAPS = {"swim": 60, "bike": 120, "run": 75, "brick": 90}


def mondays(first: str, last: str) -> list[date]:
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    return [start + timedelta(days=7 * i) for i in range((end - start).days // 7 + 1)]


def with_workouts(inputs, *ids):
    return dataclasses.replace(inputs, workouts=tuple(CAT.by_id(i) for i in ("rest",) + ids))


def week_rules(inputs, config):
    return engine_week_rules(inputs, config, PhysioModelV1(inputs, config))


def recent(swim=0.0, bike=0.0, run=0.0):
    return {"recent_weekly_hours": {"swim": swim, "bike": bike, "run": run}}


def test_the_example_triathletes_rules():
    # profile_703.json: Monday 2027-01-04 to Sunday 2027-04-25, 8 recent hours, ceiling 10 h
    rules = week_rules(physio_inputs(), load_config())
    # 0.67 x 480 = 321.6 -> 330 min; step-down 0.40 x 480 = 192 -> 195; race step 0.40 x 480 x 6/7 = 164.6 -> 165
    assert rules.min_week_units == {**{m: 22 for m in mondays("2027-01-04", "2027-04-05")},
                                    date(2027, 4, 12): 13, date(2027, 4, 19): 11}
    days = len(rules.week_cap_fraction)
    assert days == 111
    assert rules.week_cap_fraction[:days - 13] == (None,) * (days - 13)
    assert rules.week_cap_fraction[days - 13:days - 6] == (0.8,) * 7                    # step-down week
    assert rules.week_cap_fraction[days - 6:] == pytest.approx((0.5 * 6 / 7,) * 6)        # race step, pro rata
    assert rules.session_cap_minutes[:days - 10] == (None,) * (days - 10)
    assert all(caps == TRI_CAPS for caps in rules.session_cap_minutes[days - 10:])
    assert rules.pick_tolerance == 0.0                    # phase 1: the best predicted time (decision TL-10)
    # each taper week's cap floor: one shortest session, 30 min (decision TL-11), whatever the recent hours
    assert rules.week_cap_floor_units == {date(2027, 4, 12): 2, date(2027, 4, 19): 2}
    assert week_rules(physio_inputs(**recent()), load_config()).week_cap_floor_units == rules.week_cap_floor_units


def test_the_cap_floor_is_the_shortest_session_the_weeks_days_allow():
    # with only 60- and 90-min rides the floor is 60 min; a 45-min late cap leaves no ride in the race step
    # (the last 10 days), so that week has no floor, and the step-down week keeps its 60 min from its first days
    inputs = with_workouts(physio_inputs(), "bike_easy_60", "bike_endurance_90")
    assert week_rules(inputs, load_config()).week_cap_floor_units == {date(2027, 4, 12): 4, date(2027, 4, 19): 4}
    config = load_config().with_values({"late_session_cap_minutes": {"ironman_70_3": {"bike": 45}}})
    assert week_rules(inputs, config).week_cap_floor_units == {date(2027, 4, 12): 4}


def test_build_problem_carries_the_rules():
    inputs, config = physio_inputs(), load_config()
    problem = build_problem(inputs, PhysioModelV1(inputs, config), config)
    assert problem.rules == week_rules(inputs, config)


def test_recent_hours_count_only_the_events_sports():
    # the triathlete's 1.5 / 4 / 2.5 h, before a marathon: only the 2.5 h of running counts
    inputs = physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000)
    rules = week_rules(inputs, load_config())
    assert rules.min_week_units[date(2027, 1, 4)] == 7                # 0.67 x 150 = 100.5 -> 105 min
    assert rules.session_cap_minutes[-1] == {"run": 90}


def test_below_the_beginner_floor_only_the_taper_has_a_minimum_and_the_caps_stay():
    beginner = week_rules(physio_inputs(**recent(swim=0.5, bike=1, run=0.25)), load_config())   # 1.75 h < 2 h
    example = week_rules(physio_inputs(), load_config())
    # no minimum outside the taper; each taper week asks for its cap floor, one 30-min session (decision TL-15)
    assert beginner.min_week_units == beginner.week_cap_floor_units == {date(2027, 4, 12): 2, date(2027, 4, 19): 2}
    assert beginner.week_cap_fraction == example.week_cap_fraction
    assert beginner.session_cap_minutes == example.session_cap_minutes
    at_floor = week_rules(physio_inputs(**recent(bike=2)), load_config())                     # 2 h: 0.67 x 120 -> 90
    assert at_floor.min_week_units[date(2027, 1, 4)] == 6


def test_a_lone_race_eve_never_has_a_minimum():
    # a 10 km (one taper step) on Tuesday 2027-04-20: the race step is the week of 12 April and race week's Monday, a
    # 1-day fragment that is race eve alone, so it gets no minimum, below the floor (1 h) or at it (2 h: the 40 %
    # minimum would be 0.40 x 120 x 1/7 = 6.9 min, one session); its cap floor stays, so a session there is allowed
    # (the owner's decision of 2026-12-05, TL-13)
    def rules(race_date, hours):
        return week_rules(physio_inputs(goal_event_id="synthetic-10k", goal_time_seconds=2700, race_date=race_date,
                                        **recent(run=hours)), load_config())
    tuesday = rules("2027-04-20", 1)
    assert tuesday.min_week_units == {date(2027, 4, 12): 2}
    assert tuesday.week_cap_floor_units == {date(2027, 4, 12): 2, date(2027, 4, 19): 2}
    at_floor = rules("2027-04-20", 2)
    assert at_floor.min_week_units.get(date(2027, 4, 19), 0) == 0
    assert at_floor.min_week_units[date(2027, 4, 12)] == 4                    # 0.40 x 120 x 6/7 = 41.1 -> 45 min
    assert at_floor.week_cap_floor_units[date(2027, 4, 19)] == 2
    # on Wednesday the fragment has 2 block days (Monday and Tuesday) and gets its minimum, below the floor or at it
    assert rules("2027-04-21", 1).min_week_units == {date(2027, 4, 12): 2, date(2027, 4, 19): 2}
    assert rules("2027-04-21", 2).min_week_units[date(2027, 4, 19)] == 2      # 0.40 x 120 x 2/7 = 13.7 -> 30


@pytest.mark.parametrize("hours, minimum", [(8, 2), (1, 2)])         # the example's 8 h, and below the floor
def test_a_sunday_start_1_day_taper_week_keeps_its_minimum(hours, minimum):
    # a 70.3 (two taper steps) from Sunday 2027-04-18: the step-down week is that Sunday alone, which is not race
    # eve, so it keeps its minimum (the coordinator's ruling on the owner's race-eve rule, TL-13 and TL-15): at 8 h
    # 0.40 x 480 x 1/7 = 27.4 -> 30 min, below the floor its cap floor, one 30-min session
    rules = week_rules(physio_inputs(block_start_date="2027-04-18", **recent(swim=hours / 4, bike=hours / 2,
                                                                             run=hours / 4)), load_config())
    assert rules.min_week_units[date(2027, 4, 12)] == minimum
    assert rules.week_cap_floor_units == {date(2027, 4, 12): 2, date(2027, 4, 19): 2}


@pytest.mark.parametrize("hours", [1, 8])
def test_a_1_day_block_is_race_eve_alone_and_has_no_minimum(hours):
    rules = week_rules(physio_inputs(block_start_date="2027-04-24", **recent(swim=hours / 4, bike=hours / 2,
                                                                             run=hours / 4)), load_config())
    assert rules.min_week_units == {}
    assert rules.week_cap_floor_units == {date(2027, 4, 19): 2}            # a session there stays allowed


def test_a_below_floor_taper_minimum_is_capped_at_the_ceiling_pro_rata():
    # a 1-hour ceiling and a Wednesday 10 km: the 2-day fragment's share of the ceiling is 60 x 2/7 = 17 min, below
    # one 30-min session, so it has no minimum (and no session can fit it); the full race-step week keeps 30 min
    inputs = physio_inputs(goal_event_id="synthetic-10k", goal_time_seconds=2700, race_date="2027-04-21",
                           weekly_hours_ceiling=1, **recent(run=1))
    assert week_rules(inputs, load_config()).min_week_units == {date(2027, 4, 12): 2}


def test_at_the_beginner_floor_the_taper_minimum_is_the_fraction_of_recent_hours():
    # 2 h of running before a marathon: 0.40 x 120 = 48 -> 60 min in the step-down week, 0.40 x 120 x 6/7 = 41.1
    # -> 45 in the race step, not the below-floor 30
    inputs = physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000, **recent(run=2))
    rules = week_rules(inputs, load_config())
    assert rules.min_week_units[date(2027, 4, 12)] == 4 and rules.min_week_units[date(2027, 4, 19)] == 3


def test_minimums_are_capped_at_the_ceiling():
    # 20 recent hours against a 10-hour ceiling: 0.67 x 1200 = 804 min is capped at 600
    rules = week_rules(physio_inputs(**recent(swim=4, bike=10, run=6)), load_config())
    assert rules.min_week_units[date(2027, 1, 4)] == 40
    assert rules.min_week_units[date(2027, 4, 12)] == 32              # 0.40 x 1200 = 480
    assert rules.min_week_units[date(2027, 4, 19)] == 28              # 0.40 x 1200 x 6/7 = 411.4 -> 420


def test_a_taper_minimum_is_capped_at_the_ceiling_pro_rata():
    # 40 recent hours: the race step's 0.40 x 2400 x 6/7 = 822.9 min is capped at 600 x 6/7 = 514.3, and the
    # catalogue's totals 510 and 525 straddle it: rounding up would pass the cap, so the minimum is 510
    rules = week_rules(physio_inputs(**recent(swim=8, bike=20, run=12)), load_config())
    assert rules.min_week_units[date(2027, 4, 19)] == 34
    assert rules.min_week_units[date(2027, 4, 12)] == 40


def test_a_minimum_the_catalogue_cannot_make_is_rounded_up_to_one_it_can():
    # only one-hour rides: 0.67 x 180 = 120.6 min cannot be met by 135, so the minimum is three rides
    inputs = with_workouts(physio_inputs(**recent(bike=3)), "bike_easy_60")
    assert week_rules(inputs, load_config()).min_week_units[date(2027, 1, 4)] == 12


def test_rounding_up_never_passes_the_ceiling():
    # the same rides under a 1:45 ceiling: 105 min is the cap, 120 the next total, so one ride (60) is the minimum
    inputs = with_workouts(physio_inputs(weekly_hours_ceiling=1.75, **recent(bike=3)), "bike_easy_60")
    assert week_rules(inputs, load_config()).min_week_units[date(2027, 1, 4)] == 4


def test_the_late_session_caps_shape_the_taper_minimums():
    # only 2-hour runs before a Sunday marathon: the last 10 days (from Thursday of the step-down week) allow
    # none, so the step-down week's minimum (0.40 x 240 = 96) is one run on Monday to Wednesday, and the race step,
    # which can only rest, has none
    inputs = with_workouts(physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000,
                                         **recent(run=4)), "run_long_120")
    rules = week_rules(inputs, load_config())
    assert rules.min_week_units[date(2027, 1, 4)] == 16                # 0.67 x 240 = 160.8 -> two runs
    assert rules.min_week_units[date(2027, 4, 12)] == 8
    assert date(2027, 4, 19) not in rules.min_week_units


def test_a_wednesday_race_splits_the_race_step_across_two_weeks():
    # a half marathon (one taper step) on Wednesday 2027-04-21: the race step is the week of 12 April and the
    # Monday and Tuesday of race week (share 2/7); the week before it is an ordinary full week
    inputs = physio_inputs(goal_event_id="synthetic-half-marathon", goal_time_seconds=6000,
                           race_date="2027-04-21", **recent(run=3.5))
    rules = week_rules(inputs, load_config())
    assert rules.min_week_units[date(2027, 4, 5)] == 10                # 0.67 x 210 = 140.7 -> 150
    assert rules.min_week_units[date(2027, 4, 12)] == 6                # 0.40 x 210 = 84 -> 90
    assert rules.min_week_units[date(2027, 4, 19)] == 2                # 0.40 x 210 x 2/7 = 24 -> 30
    assert rules.week_cap_fraction[-10:] == pytest.approx((None,) + (0.5,) * 7 + (0.5 * 2 / 7,) * 2)
    assert rules.session_cap_minutes[-11] is None and rules.session_cap_minutes[-10] == {"run": 75}


def test_a_partial_first_week_outside_the_taper_has_no_minimum():
    rules = week_rules(physio_inputs(block_start_date="2027-01-07"), load_config())      # a Thursday
    assert date(2027, 1, 4) not in rules.min_week_units and rules.min_week_units[date(2027, 1, 11)] == 22


@pytest.mark.parametrize("name, value, named", [
    ("taper_steps", {"marathon": 2}, "ironman_70_3"),
    ("taper_steps", {"ironman_70_3": 0}, "taper_steps"),
    ("late_session_cap_minutes", {"marathon": {"run": 90}}, "ironman_70_3"),
    ("late_session_cap_minutes", {"ironman_70_3": {"run": 75.5}}, "run"),
    ("taper_cap_fraction", {"race_step": 0.5}, "step_down"),
    ("taper_cap_fraction", {"race_step": -0.5, "step_down": 0.8}, "race_step"),
    ("consistency_min_fraction", float("nan"), "consistency_min_fraction"),
    ("late_session_days", 10.5, "late_session_days"),
    ("pick_tolerance", -0.01, "pick_tolerance"),
])
def test_an_unusable_rule_parameter_is_a_config_error(name, value, named):
    with pytest.raises(ConfigError, match=named) as error:
        week_rules(physio_inputs(), load_config().with_values({name: value}))
    assert name in str(error.value)
