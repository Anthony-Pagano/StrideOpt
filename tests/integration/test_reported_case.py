"""The reported case end to end (design acceptance 8 and section 6) and the plan command's error path
for a configuration it cannot use (Review Focus 3).

The plans here use the production configuration, `load_config()`, at eps scale 2: what the API runs
(api/settings.py). They are not pinned to `physio_fixtures.PINNED`, so a change to a placeholder in
physio_v1.yaml moves them; that is the point of a plan-level check.
"""
import json
from datetime import date, timedelta

import pytest
from sqlalchemy.orm import Session

from cli.main import main
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.events.db import open_db
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.planning.plan import build_problem, make_plan
from optimiser.planning.result import PlanResult, WeekSummary
from optimiser.profile.prepare import PlanInputs, prepare_inputs
from optimiser.profile.schema import Profile
from physio_fixtures import EXAMPLE_PROFILE, REPORTED_PROFILE, fixture_db_path

API_EPS_SCALE = 2.0


def reported_profile() -> Profile:
    return Profile.model_validate(json.loads(REPORTED_PROFILE.read_text()))


def reported_case_inputs() -> PlanInputs:
    engine = open_db(fixture_db_path(), create=False)
    try:
        with Session(engine) as session:
            return prepare_inputs(reported_profile(), session, load_config(), load_catalogue())
    finally:
        engine.dispose()


def plan_reported_case(eps_scale: float) -> PlanResult:
    """The reported profile planned with the production configuration, as the API plans it."""
    engine = open_db(fixture_db_path(), create=False)
    try:
        with Session(engine) as session:
            return make_plan(reported_profile(), session, load_config(), load_catalogue(), eps_scale=eps_scale)
    finally:
        engine.dispose()


@pytest.fixture(scope="module")
def plan() -> PlanResult:
    """The reported case at the API's eps scale, planned once for the module (about 20 s)."""
    return plan_reported_case(API_EPS_SCALE)


def is_full_week(week: WeekSummary, block_start: date, race_date: date) -> bool:
    """A Monday-to-Sunday week lying wholly inside the block, before race day."""
    return week.week_start >= block_start and week.week_start + timedelta(days=6) < race_date


def sessions_per_full_week(result: PlanResult, block_start: date, race_date: date) -> list[int]:
    """Days that are not rest, for each full week of the plan, in order."""
    full = [w.week_start for w in result.weekly_summary if is_full_week(w, block_start, race_date)]
    return [sum(1 for day in result.days
                if day.sport != "rest" and monday <= day.date <= monday + timedelta(days=6))
            for monday in full]


def mean_sessions_per_full_week(result: PlanResult) -> float:
    profile = reported_profile()
    sessions = sessions_per_full_week(result, profile.block_start_date, profile.race_date)
    return sum(sessions) / len(sessions)


def test_full_weeks_are_the_mondays_to_sundays_inside_the_block(plan):
    profile = reported_profile()        # Thursday 2026-12-03 to Friday 2027-03-19
    full = [w.week_start for w in plan.weekly_summary if is_full_week(w, profile.block_start_date, profile.race_date)]
    assert (full[0], full[-1], len(full)) == (date(2026, 12, 7), date(2027, 3, 8), 14)


def test_the_reported_plan_includes_bike_sessions(plan):
    # acceptance 8, second half: the athlete has no bike benchmark and 0 recent bike hours (measured: 24 rides, decision TL-10)
    assert any(day.sport == "bike" for day in plan.days)


def test_the_reported_plan_trains_well_beyond_the_reported_fault(plan):
    """A floor under the plan at the API's scale, so a slide back towards the reported fault (one easy 30-minute
    run a week, and a predicted finish no better than resting) fails here, not only in the three-sessions check below.

    Measured at scale 2 with the week rules and the production pick tolerance of 0 (2026-12-05, decision TL-10): 6.21
    sessions per full week, 115.25 hours over the block (swim 19.5, bike 42.75, run 34.5, brick 18.5), a predicted
    6:02:48 (21767.6 s) against a starting estimate of 6:37:47 (23866.8 s), i.e. 35.0 minutes faster; largest daily
    acute:chronic ratio 1.500, six days at the cap. With the 1 % pick (decision TL-8): 5.50 sessions, 84.0 hours,
    6:06:01 (21961.0 s), 31.8 minutes faster, and no swims, which is why the pick tolerance is 0 in phase 1 (the
    hours floor was 75 then, and is 100 again). With the acute:chronic limit alone (decision TL-5): 6.29 sessions,
    116.75 hours, 6:02:31 (21751.4 s), 35.3 minutes faster, four sports (swim, bike, run, brick). Before the limit
    (2026-12-03): 5.64 sessions, 116.75 hours, 6:03:13 (21792.7 s), 34.6 minutes faster. At scale 4, when this test
    was written (decision RS-8): 2.93 sessions, 48.5 hours, 6:12:54 (22374.0 s), 24.9 minutes faster, and no swims.
    """
    assert mean_sessions_per_full_week(plan) >= 5
    assert sum(day.duration_min for day in plan.days) / 60 >= 100
    assert plan.baseline_finish_seconds - plan.predicted_finish_seconds >= 30 * 60


def test_the_reported_plan_trains_every_sport(plan):
    """Each of the race's sports on its own: a brick does not stand in for swimming. Measured with the week rules and
    the production pick tolerance of 0 (decision TL-10): 19.5 h of swimming, 42.75 of cycling, 34.5 of running.
    With the 1 % pick (TL-8) the plan had no swims and this test failed; phase 2 restores the 1 % only once
    per-sport session minimums make it pass at 1 % too."""
    assert {"swim", "bike", "run"} <= {day.sport for day in plan.days}


def test_the_reported_case_averages_three_sessions_a_week(plan):
    # acceptance 8, first half. Measured 6.21 at scale 2 with the week rules (5.50 with the 1 % pick), 6.29 with the
    # acute:chronic limit alone (5.64 before it, and 4.50 at scale 1); it failed at scale 4 (2.93, ε-mode under-training, decision M3-16) and was a strict expected failure
    # until the API's default became 2 (RS-8).
    assert mean_sessions_per_full_week(plan) >= 3


def test_the_reported_plan_does_not_sit_in_an_edge_box(plan):
    """Replayed day by day, floor + fitness of every sport stays inside the model's box range.

    Outside it the box key clamps to the first or last box, merging states the search should keep apart.
    """
    inputs = reported_case_inputs()
    model = PhysioModelV1(inputs, load_config())
    problem = build_problem(inputs, model, load_config())
    eps = model.default_eps(API_EPS_SCALE)
    by_id = {w.id: w for w in problem.workouts}
    state = problem.initial_state
    states = [state]
    for day in plan.days:
        step = model.step(state, day.date, by_id[day.workout_id])
        assert step.feasible
        state = step.next_state
        states.append(state)
    states.append(model.overnight(state))
    for i, sport in enumerate(model.sports):
        lo, hi, _ = eps.fitness[i]
        reached = [model.z_floor[i] + s[i] for s in states]
        assert lo <= min(reached) and max(reached) <= hi, (sport, lo, hi, min(reached), max(reached))


def _profile_inputs(data: dict) -> PlanInputs:
    engine = open_db(fixture_db_path(), create=False)
    try:
        with Session(engine) as session:
            return prepare_inputs(Profile.model_validate(data), session, load_config(), load_catalogue())
    finally:
        engine.dispose()


def _reach_athletes() -> dict[str, dict]:
    reported = json.loads(REPORTED_PROFILE.read_text())
    return {
        "reported": reported,
        # every benchmark, recent hours at the 70.3 reference
        "trained": json.loads(EXAMPLE_PROFILE.read_text()) | {"recent_weekly_hours": {"swim": 2, "bike": 5, "run": 3}},
        # a 35-minute 5 km and nothing else, 0 recent hours: every sport starts below the slowest 1 %
        "below the curve": reported | {"benchmarks": {"bike": None, "swim": None, "run": {"five_k_seconds": 2100}},
                                       "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0}},
    }


@pytest.mark.parametrize("athlete", list(_reach_athletes()))
def test_a_year_of_the_strongest_workout_every_day_stays_inside_the_box_range(athlete):
    """A bound on every plan, not only the one the search finds: for each sport, the workout that raises that
    sport's fitness most, every day for 364 days, never takes floor + fitness above the top of its box range.

    The weekly ceiling and feasibility are ignored: the steps run on a copy of the model whose session tolerance,
    fatigue caps and acute:chronic limit nothing can exceed, which leaves the fitness update and the box range as they are. Each
    sport's fitness update depends only on its own fitness and the workout, and does not fall as fitness rises
    (the model contract), so the day-by-day best is the most any sequence of workouts can reach.
    """
    inputs = _profile_inputs(_reach_athletes()[athlete])
    model = PhysioModelV1(inputs, load_config())
    unbounded = load_config().with_values({
        "session_tolerance": {"base": {s: 1e9 for s in ("swim", "bike", "run")},
                              "per_fitness_z": {s: 0 for s in ("swim", "bike", "run")}},
        "fatigue_cap": {c: 1e12 for c in ("overall", "legs", "upper")},
        "acwr_max": 1e12})
    relaxed = PhysioModelV1(inputs, unbounded)
    eps, relaxed_eps = model.default_eps(API_EPS_SCALE), relaxed.default_eps(API_EPS_SCALE)
    assert relaxed_eps.fitness == eps.fitness and relaxed.z_floor == model.z_floor
    workouts = build_problem(inputs, relaxed, unbounded).workouts
    day = inputs.profile.block_start_date
    for i, sport in enumerate(model.sports):
        lo, hi, _ = eps.fitness[i]
        state = relaxed.initial_state()
        highest = model.z_floor[i] + state[i]
        for _ in range(364):
            steps = [relaxed.step(state, day, w) for w in workouts]
            assert all(s.feasible for s in steps)
            state = max((s.next_state for s in steps), key=lambda x: x[i])
            highest = max(highest, model.z_floor[i] + state[i])
        assert highest <= hi, (athlete, sport, lo, hi, highest)


def _short_reported_profile(tmp_path) -> str:
    data = json.loads(REPORTED_PROFILE.read_text()) | {"block_start_date": "2027-04-19", "race_date": "2027-04-24"}
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(data))
    return str(path)


def _without_the_70_3_reference():
    table = load_config().value("reference_weekly_hours")
    del table["ironman_70_3"]
    return {"reference_weekly_hours": table}


def _swim_fitness_tau_of_zero():
    table = load_config().value("fitness_tau_days")
    table["swim"] = 0
    return {"fitness_tau_days": table}


@pytest.mark.parametrize("overrides, named", [
    (_without_the_70_3_reference, ("reference_weekly_hours", "ironman_70_3")),
    (_swim_fitness_tau_of_zero, ("fitness_tau_days", "swim")),
], ids=["no reference volume for the event", "fitness_tau_days of 0"])
def test_plan_command_reports_an_unusable_configuration_in_one_line(tmp_path, capsys, monkeypatch, overrides, named):
    config = load_config().with_values(overrides())
    monkeypatch.setattr("cli.plan_command.load_config", lambda: config)
    capsys.readouterr()
    code = main(["plan", "--profile", _short_reported_profile(tmp_path), "--db", str(fixture_db_path())])
    io = capsys.readouterr()
    assert code == 2 and io.out == ""
    assert len(io.err.strip().splitlines()) == 1 and io.err.startswith("optimiser: error:")
    assert all(word in io.err for word in named), io.err
