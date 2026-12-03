import json, pytest
from pathlib import Path
from sqlalchemy.orm import Session
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import ConfigError, load_config
from optimiser.events.db import DistributionNotFound, EventNotFound, open_db, upsert_event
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
    assert 17500 < x.baseline_finish_seconds < 21000          # about 5 h 24 min for this athlete
    s = x.baseline.sports
    # The example athlete trains 1.5 / 4 / 2.5 h a week against the 70.3 reference of 2 / 5 / 3, so the start sits
    # below the benchmarks' potential (2300.0, 9643.2, 6673.3 s; z -0.05, 0.47, 0.69; finish 19156 s before).
    assert (s["swim"].potential_split_s, s["bike"].potential_split_s, s["run"].potential_split_s) == pytest.approx(
        (2300.0, 9643.2, 6673.3), abs=1.0)
    assert (s["swim"].split_s, s["bike"].split_s, s["run"].split_s) == pytest.approx((2326.5, 9740.0, 6807.2), abs=1.0)
    assert (s["swim"].z, s["bike"].z, s["run"].z) == pytest.approx((-0.11, 0.39, 0.57), abs=0.02)
    assert x.baseline_finish_seconds == pytest.approx(19414, abs=3)
    assert not any(b.clamped for b in s.values())

REPORTED = {"goal_event_id": "synthetic-703", "goal_time_seconds": 21600, "block_start_date": "2026-12-03",
            "race_date": "2027-03-19", "weekly_hours_ceiling": 12, "gender": "M", "age_group": "18-24",
            "benchmarks": {"bike": None, "run": {"five_k_seconds": 1440},
                           "swim": {"css_400_seconds": 300, "css_200_seconds": 120}},
            "recent_weekly_hours": {"swim": 1, "bike": 0, "run": 0}}

def test_reported_profile_starts_at_the_design_estimate(fixture_engine):
    with Session(fixture_engine) as s:
        x = prepare_inputs(Profile.model_validate(REPORTED), s, CFG, CAT)
    assert x.baseline_finish_seconds == pytest.approx(23866, abs=10)          # 6:37:46
    assert x.baseline_finish_seconds == pytest.approx(
        sum(b.split_s for b in x.baseline.sports.values()) + sum(x.transition_seconds.values()))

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

def test_event_without_distributions(tmp_path):
    engine = open_db(tmp_path / "events.sqlite")
    with Session(engine) as s:
        upsert_event(s, id="synthetic-703", name="x", event_type="ironman_70_3")
        s.commit()
    with pytest.raises(DistributionNotFound, match="synthetic-703"):
        prepare(engine)
    engine.dispose()


def _changed(name, path, value):
    table = CFG.value(name)
    entry = table
    for key in path[:-1]:
        entry = entry[key]
    entry[path[-1]] = value
    return CFG.with_values({name: table})


@pytest.mark.parametrize("name, path, value", [
    ("fitness_tau_days", ("swim",), 0),
    ("transfer", ("bike", "run"), -1.0),
    ("recent_training", ("stimulus_per_hour",), -50),
])
def test_an_invalid_model_parameter_is_a_config_error_before_the_baseline(fixture_engine, name, path, value):
    # the baseline's steady-state fitness uses these before the model is built: without the model's own checks
    # first they would surface as ZeroDivisionError or a ValueError about the stimulus, not as a ConfigError
    with Session(fixture_engine) as s, pytest.raises(ConfigError, match=name):
        prepare_inputs(Profile.model_validate(EXAMPLE), s, _changed(name, path, value), CAT)
