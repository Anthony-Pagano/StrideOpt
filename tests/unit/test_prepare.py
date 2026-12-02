import json, pytest
from pathlib import Path
from sqlalchemy.orm import Session
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.events.db import DistributionNotFound, EventNotFound
from optimiser.profile.prepare import prepare_inputs
from optimiser.profile.schema import Profile

EXAMPLE = json.loads((Path(__file__).parents[2] / "cli" / "examples" / "profile_703.json").read_text())
CFG, CAT = load_config(), load_catalogue()

def prepare(engine, **changes):
    with Session(engine) as s:
        return prepare_inputs(Profile.model_validate(EXAMPLE | changes), s, CFG, CAT)

def test_full_triathlon_profile(fixture_engine):
    x = prepare(fixture_engine)
    assert (x.event_type.name, x.stratum.age_group, x.distributions.pooled) == ("ironman_70_3", "30-34", False)
    assert len(x.workouts) == 41 and x.workouts[0].id == "rest"
    assert [s.extrapolated for s in x.baseline.sports.values()] == [False, False, False]
    assert x.transition_seconds == pytest.approx({"t1": 300, "t2": 240}, abs=3)
    splits = sum(s.split_s for s in x.baseline.sports.values())
    assert x.baseline_finish_seconds == pytest.approx(splits + sum(x.transition_seconds.values()))
    assert 17500 < x.baseline_finish_seconds < 21000          # about 5 h 20 min for this athlete

def test_fitter_athlete_has_higher_z_and_faster_finish(fixture_engine):
    base = prepare(fixture_engine)
    fit = prepare(fixture_engine, benchmarks={"bike": {"ftp_watts": 300}, "run": {"ten_k_seconds": 2400},
                                              "swim": {"css_400_seconds": 400, "css_200_seconds": 192}})
    assert all(fit.baseline.sports[s].z > base.baseline.sports[s].z for s in ("swim", "bike", "run"))
    assert fit.baseline_finish_seconds < base.baseline_finish_seconds

def test_missing_swim_benchmark_is_extrapolated_and_gets_an_anchor(fixture_engine):
    x = prepare(fixture_engine, benchmarks={"bike": {"ftp_watts": 250}, "run": {"ten_k_seconds": 2700}})
    assert x.baseline.sports["swim"].extrapolated is True
    assert x.baseline.anchors.css_speed_mps > 0

def test_marathon_profile_uses_only_run_workouts(fixture_engine):
    x = prepare(fixture_engine, goal_event_id="synthetic-marathon", goal_time_seconds=13000)
    assert list(x.baseline.sports) == ["run"] and x.transition_seconds == {}
    assert len(x.workouts) == 14 and {w.sport for w in x.workouts} == {"rest", "run"}
    assert x.baseline_finish_seconds == pytest.approx(x.baseline.sports["run"].split_s)

def test_unknown_event(fixture_engine):
    with pytest.raises(EventNotFound):
        prepare(fixture_engine, goal_event_id="nope")

def test_no_benchmark_for_the_event(fixture_engine):
    with pytest.raises(ValueError, match="at least one benchmark"):
        prepare(fixture_engine, goal_event_id="synthetic-marathon", benchmarks={"bike": {"ftp_watts": 250}})
