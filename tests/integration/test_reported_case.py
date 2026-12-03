"""The reported case end to end (design acceptance 8 and section 6) and the plan command's error path
for a configuration it cannot use (Review Focus 3).

The plans here use the production configuration, `load_config()`, at eps scale 4: what the API runs
(api/settings.py). They are not pinned to `physio_fixtures.PINNED`, so a change to a placeholder in
physio_v1.yaml moves them; that is the point of a plan-level check.
"""
import functools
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
from physio_fixtures import REPORTED_PROFILE, fixture_db_path

API_EPS_SCALE = 4.0


def reported_profile() -> Profile:
    return Profile.model_validate(json.loads(REPORTED_PROFILE.read_text()))


@functools.lru_cache(maxsize=None)
def reported_case_inputs() -> PlanInputs:
    engine = open_db(fixture_db_path(), create=False)
    try:
        with Session(engine) as session:
            return prepare_inputs(reported_profile(), session, load_config(), load_catalogue())
    finally:
        engine.dispose()


@functools.lru_cache(maxsize=None)
def plan_reported_case(eps_scale: float) -> PlanResult:
    """The reported profile planned with the production configuration, as the API plans it."""
    engine = open_db(fixture_db_path(), create=False)
    try:
        with Session(engine) as session:
            return make_plan(reported_profile(), session, load_config(), load_catalogue(), eps_scale=eps_scale)
    finally:
        engine.dispose()


def is_full_week(week: WeekSummary, block_start: date, race_date: date) -> bool:
    """A Monday-to-Sunday week lying wholly inside the block, before race day."""
    return week.week_start >= block_start and week.week_start + timedelta(days=6) < race_date


def sessions_per_full_week(result: PlanResult, block_start: date, race_date: date) -> list[int]:
    """Days that are not rest, for each full week of the plan, in order."""
    full = [w.week_start for w in result.weekly_summary if is_full_week(w, block_start, race_date)]
    return [sum(1 for day in result.days
                if day.sport != "rest" and monday <= day.date <= monday + timedelta(days=6))
            for monday in full]


def test_full_weeks_are_the_mondays_to_sundays_inside_the_block():
    profile = reported_profile()        # Thursday 2026-12-03 to Friday 2027-03-19
    weeks = plan_reported_case(API_EPS_SCALE).weekly_summary
    full = [w.week_start for w in weeks if is_full_week(w, profile.block_start_date, profile.race_date)]
    assert (full[0], full[-1], len(full)) == (date(2026, 12, 7), date(2027, 3, 8), 14)


@pytest.mark.xfail(strict=True, reason="ε-mode under-training at scale 4, decision M3-16")
def test_the_reported_case_gets_a_real_training_plan():
    # At eps scale 2 the same plan averages 5.6 sessions over its full weeks and includes bike sessions
    # (measured when this test was written; decision RS-8).
    profile = reported_profile()
    result = plan_reported_case(API_EPS_SCALE)
    sessions = sessions_per_full_week(result, profile.block_start_date, profile.race_date)
    assert sum(sessions) / len(sessions) >= 3
    assert any(day.sport == "bike" for day in result.days)


def test_the_reported_plan_does_not_sit_in_an_edge_box():
    """Replayed day by day, floor + fitness of every sport stays inside the model's box range.

    Outside it the box key clamps to the first or last box, merging states the search should keep apart.
    """
    result = plan_reported_case(API_EPS_SCALE)
    inputs = reported_case_inputs()
    model = PhysioModelV1(inputs, load_config())
    problem = build_problem(inputs, model)
    eps = model.default_eps(API_EPS_SCALE)
    by_id = {w.id: w for w in problem.workouts}
    state = problem.initial_state
    states = [state]
    for day in result.days:
        step = model.step(state, day.date, by_id[day.workout_id])
        assert step.feasible
        state = step.next_state
        states.append(state)
    states.append(model.overnight(state))
    for i, sport in enumerate(model.sports):
        lo, hi, _ = eps.fitness[i]
        reached = [model.z_floor[i] + s[i] for s in states]
        assert lo <= min(reached) and max(reached) <= hi, (sport, lo, hi, min(reached), max(reached))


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
