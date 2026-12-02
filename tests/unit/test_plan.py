import json, pytest
from datetime import date, timedelta
from pathlib import Path
from sqlalchemy.orm import Session
import optimiser.planning.plan as plan_module
from optimiser.catalogue.schema import Catalogue, load_catalogue
from optimiser.events.db import open_db
from optimiser.planning.plan import make_plan
from optimiser.profile.schema import Profile
from optimiser.search.problem import NoFeasibleSchedule
from physio_fixtures import fixture_db_path, physio_config

EXAMPLE = json.loads((Path(__file__).parents[2] / "cli" / "examples" / "profile_703.json").read_text())
CAT = load_catalogue()
SMALL = Catalogue(version="small", provenance=CAT.provenance,
                  workouts=tuple(CAT.by_id(i) for i in ("rest", "bike_easy_60", "run_easy_45", "bike_threshold_60")))

def plan(days, catalogue=CAT, start="2027-01-04", **kwargs):
    race = (date.fromisoformat(start) + timedelta(days=days)).isoformat()
    profile = Profile.model_validate(EXAMPLE | {"block_start_date": start, "race_date": race} | kwargs.pop("profile", {}))
    with Session(open_db(fixture_db_path(), create=False)) as s:
        return make_plan(profile, s, physio_config(), catalogue, **kwargs)

def test_exact_plan_on_a_tiny_problem_matches_the_prototype():
    r = plan(4, SMALL, mode="exact")
    assert [d.workout_id for d in r.days] == ["rest"] * 4
    assert (r.qualified, r.goal_seconds) == (False, 18000)
    assert r.predicted_finish_seconds == pytest.approx(19596.5068, abs=1e-3)
    assert r.total_fatigue_cost == pytest.approx(0.44131, abs=1e-5)
    assert r.miss_seconds == pytest.approx(1596.5068, abs=1e-3)
    assert (r.search_meta.mode, r.search_meta.eps_scale, r.search_meta.retries, r.search_meta.layers) == ("exact", None, 0, 4)

def test_plan_shape_for_a_full_week():
    r = plan(7, eps_scale=2.0)
    assert [d.date for d in r.days] == [date(2027, 1, 4) + timedelta(days=i) for i in range(7)]
    assert sum(d.workout_id != "rest" for d in r.days) >= 1                      # a full week needs a session
    assert r.weekly_summary[0].week_start == date(2027, 1, 4) and r.weekly_summary[0].ceiling_minutes == 600
    assert r.weekly_summary[0].minutes_used == sum(d.duration_min for d in r.days) <= 600
    assert list(r.predicted_splits) == ["swim", "t1", "bike", "t2", "run"]
    assert sum(r.predicted_splits.values()) == pytest.approx(r.predicted_finish_seconds)
    assert r.qualified == (r.predicted_finish_seconds <= r.goal_seconds)
    assert r.baseline_finish_seconds == pytest.approx(19156.46, abs=0.5)
    assert (r.search_meta.mode, r.search_meta.eps_scale, r.search_meta.retries) == ("eps", 2.0, 0)

def test_days_carry_names_and_absolute_targets():
    r = plan(7, eps_scale=2.0)
    for d in r.days:
        w = CAT.by_id(d.workout_id)
        assert (d.name, d.sport, d.duration_min) == (w.name, w.sport, w.total_duration_min)
        assert len(d.segments_absolute) == len(w.segments)
    session = next(d for d in r.days if d.workout_id != "rest")
    assert session.segments_absolute[0].target.endswith(("W", "/km", "/100m"))

def test_provenance_lists_every_parameter_and_the_catalogue():
    r = plan(1, SMALL, mode="exact")
    names = [p.parameter for p in r.model_provenance]
    assert names[:-1] == [p.name for p in physio_config().provenance()] and names[-1] == "catalogue"
    assert len(names) == 27 and all(p.status in ("decision", "assumption", "evidence") for p in r.model_provenance)
    assert r.model_provenance[-1].value == "small"

def test_one_day_block():
    r = plan(1, SMALL, mode="exact")
    assert len(r.days) == 1 and len(r.weekly_summary) == 1

def test_athlete_with_no_recent_training_still_gets_a_plan():
    r = plan(3, SMALL, mode="exact", profile={"recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0}})
    assert len(r.days) == 3 and r.total_fatigue_cost >= 0

def test_marathon_plan_has_one_split():
    r = plan(3, mode="eps", eps_scale=2.0, profile={"goal_event_id": "synthetic-marathon", "goal_time_seconds": 13000})
    assert list(r.predicted_splits) == ["run"] and {d.sport for d in r.days} <= {"rest", "run"}

def test_eps_mode_retries_with_a_finer_eps(monkeypatch):
    real, scales = plan_module.solve, []
    def flaky(problem, mode, eps, progress=None):
        scales.append(eps.fitness[0][2])
        if len(scales) == 1:
            raise NoFeasibleSchedule("merged away")
        return real(problem, mode, eps, progress)
    monkeypatch.setattr(plan_module, "solve", flaky)
    r = plan(3, SMALL, eps_scale=2.0)
    assert (r.search_meta.retries, r.search_meta.eps_scale) == (1, 1.0)
    assert scales[1] == pytest.approx(scales[0] / 2)

def test_eps_mode_gives_up_after_the_configured_retries(monkeypatch):
    calls = []
    def never(problem, mode, eps, progress=None):
        calls.append(1)
        raise NoFeasibleSchedule("still nothing")
    monkeypatch.setattr(plan_module, "solve", never)
    with pytest.raises(NoFeasibleSchedule, match="still nothing"):
        plan(3, SMALL)
    assert len(calls) == 3                                   # the first attempt + search_eps_retries (2)

def test_replay_mismatch_is_refused(monkeypatch):
    import dataclasses
    real = plan_module.solve
    monkeypatch.setattr(plan_module, "solve",
                        lambda *a, **k: dataclasses.replace(real(*a, **k), total_cost=123.0))
    with pytest.raises(RuntimeError, match="123"):
        plan(2, SMALL, mode="exact")

def test_progress_is_passed_through():
    seen = []
    plan(3, SMALL, mode="exact", progress=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]
