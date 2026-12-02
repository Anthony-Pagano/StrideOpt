from datetime import date, timedelta

import pytest
from sqlalchemy.orm import Session

import api.validation as validation
from api.schemas import ProfileRequest
from api.validation import ProfileInvalid, check_profile
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import ConfigError, load_config
from optimiser.events.db import DistributionNotFound, open_db
from optimiser.profile.schema import Benchmarks, BikeBenchmarks, Profile
from physio_fixtures import fixture_db_path

START = date(2027, 1, 4)
BENCH = {
    "bike": {"ftp_watts": 250},
    "run": {"ten_k_seconds": 2700},
    "swim": {"css_400_seconds": 440, "css_200_seconds": 210},
}


def req(days: int = 14, **changes) -> ProfileRequest:
    data = {
        "goal_event_id": "synthetic-703",
        "goal_time_seconds": 18000,
        "block_start_date": START,
        "race_date": START + timedelta(days=days),
        "weekly_hours_ceiling": 10,
        "gender": "male",
        "age_group": "30-34",
        "benchmarks": BENCH,
        "recent_weekly_hours": {"swim": 1.5, "bike": 4, "run": 2.5},
    }
    data.update(changes)
    return ProfileRequest.model_validate(data)


@pytest.fixture
def session():
    with Session(open_db(fixture_db_path(), create=False)) as s:
        yield s


@pytest.fixture(scope="module")
def config():
    return load_config()


@pytest.fixture(scope="module")
def catalogue():
    return load_catalogue()


def test_valid_profile_maps_to_engine_profile(session, config, catalogue):
    p = check_profile(req(), session, config, catalogue)
    assert isinstance(p, Profile)
    assert p.gender == "M"
    assert p.block_start_date == START
    assert p.race_date == START + timedelta(days=14)
    assert p.goal_time_seconds == 18000


def test_race_date_must_follow_block_start(session, config, catalogue):
    with pytest.raises(ProfileInvalid, match="race_date must be after block_start_date"):
        check_profile(req(days=0), session, config, catalogue)


@pytest.mark.parametrize(
    "days,message",
    [(6, "at least 1 full week"), (365, "at most 52 weeks"), (7, None), (364, None)],
)
def test_block_length_bounds(session, config, catalogue, days, message):
    r = req(days=days)
    if message is None:
        check_profile(r, session, config, catalogue)
    else:
        with pytest.raises(ProfileInvalid, match=message):
            check_profile(r, session, config, catalogue)


def test_unknown_event(session, config, catalogue):
    with pytest.raises(ProfileInvalid, match="unknown goal_event_id 'nope'"):
        check_profile(req(goal_event_id="nope"), session, config, catalogue)


def test_needs_a_benchmark_for_the_event(session, config, catalogue):
    with pytest.raises(ProfileInvalid, match="at least one benchmark"):
        check_profile(req(benchmarks={}), session, config, catalogue)
    with pytest.raises(ProfileInvalid, match="at least one benchmark"):
        check_profile(
            req(goal_event_id="synthetic-marathon", goal_time_seconds=13000,
                benchmarks={"bike": {"ftp_watts": 250}}),
            session, config, catalogue,
        )


def test_missing_benchmarks_are_allowed(session, config, catalogue):
    p = check_profile(
        req(benchmarks={"run": {"ten_k_seconds": 2700}}), session, config, catalogue
    )
    assert isinstance(p, Profile)


def test_benchmarks_outside_the_event_are_accepted(session, config, catalogue):
    p = check_profile(
        req(goal_event_id="synthetic-marathon", goal_time_seconds=13000),
        session, config, catalogue,
    )
    assert isinstance(p, Profile)


def test_engine_rule_surfaces_as_message(session, config, catalogue):
    # The engine's own sub-model rule already fires when a ProfileRequest is built, so
    # model_construct bypasses it to exercise check_profile's engine-validation step.
    bad = Benchmarks.model_construct(
        bike=BikeBenchmarks.model_construct(ftp_watts=None, twenty_min_power_watts=None),
        run=None, swim=None,
    )
    r = req().model_copy(update={"benchmarks": bad})
    with pytest.raises(ProfileInvalid, match="ftp_watts or twenty_min_power_watts"):
        check_profile(r, session, config, catalogue)


def test_unknown_age_group(session, config, catalogue):
    with pytest.raises(ProfileInvalid, match="age_group"):
        check_profile(req(age_group="29-31"), session, config, catalogue)


def test_unplannable_stratum(monkeypatch, session, config, catalogue):
    def boom(*a, **k):
        raise DistributionNotFound("no 'total' distribution for this stratum")

    monkeypatch.setattr(validation, "prepare_inputs", boom)
    with pytest.raises(ProfileInvalid, match="no 'total' distribution for this stratum"):
        check_profile(req(), session, config, catalogue)


def test_config_error_is_not_a_422(monkeypatch, session, config, catalogue):
    def boom(*a, **k):
        raise ConfigError("x")

    monkeypatch.setattr(validation, "prepare_inputs", boom)
    with pytest.raises(ConfigError):
        check_profile(req(), session, config, catalogue)


@pytest.mark.parametrize(
    "changes",
    [
        {"weekly_hours_ceiling": 0},
        {"weekly_hours_ceiling": 40.5},
        {"goal_time_seconds": 0},
        {"gender": "M"},
    ],
)
def test_schema_field_rules(changes):
    with pytest.raises(ValueError):
        req(**changes)
    req(weekly_hours_ceiling=40)
