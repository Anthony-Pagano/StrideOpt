"""Shared fixtures for PhysioModelV1 tests: pinned parameters, the example athlete, built models."""

import atexit
import functools
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import Config, load_config
from optimiser.events.db import EventDistributions, get_event_distributions, open_db
from optimiser.events.fixture import build_fixture_db
from optimiser.events.types import Stratum
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.profile.prepare import PlanInputs, prepare_inputs
from optimiser.profile.schema import Profile

EXAMPLE_PROFILE = Path(__file__).parents[1] / "cli" / "examples" / "profile_703.json"
# The reported case of the starting-estimate design: no bike benchmark, recent hours swim 1, bike 0, run 0.
REPORTED_PROFILE = Path(__file__).parents[1] / "cli" / "examples" / "profile_703_untrained.json"

# The model parameters as Task 1 set them, written out so later tuning of the YAML does not move these tests.
PINNED: dict[str, Any] = {
    "fitness_tau_days": {"swim": 42, "bike": 42, "run": 42},
    "fatigue_tau_days": {"overall": 7, "legs": 5, "upper": 4},
    "diminishing_returns": {
        "family": "exponential",
        "gain_per_stimulus": {"swim": 0.0012, "bike": 0.0012, "run": 0.0012},
        "scale_z": {"swim": 0.6, "bike": 0.6, "run": 0.6},
        "power_exponent": 2.0,
        "logistic_midpoint_z": {"swim": 0.8, "bike": 0.8, "run": 0.8},
    },
    "transfer": {
        "swim": {"swim": 1.0, "bike": 0.0, "run": 0.0},
        "bike": {"swim": 0.0, "bike": 1.0, "run": 0.25},
        "run": {"swim": 0.0, "bike": 0.15, "run": 1.0},
    },
    "fatigue_fitness_relief": 0.3,
    "fatigue_cap": {"overall": 900, "legs": 800, "upper": 400},
    "session_tolerance": {
        "base": {"swim": 60, "bike": 90, "run": 60},
        "per_fitness_z": {"swim": 60, "bike": 120, "run": 70},
    },
    "fatigue_cost": {"weight": {"overall": 1.0, "legs": 0.5, "upper": 0.25}, "exponent": 2},
    "race_fatigue_penalty_z": {
        "swim": {"overall": 0.3, "legs": 0.0, "upper": 0.3},
        "bike": {"overall": 0.3, "legs": 0.3, "upper": 0.0},
        "run": {"overall": 0.3, "legs": 0.5, "upper": 0.0},
    },
    "recent_training": {
        "stimulus_per_hour": 50,
        "leg_factor": {"swim": 0.2, "bike": 1.0, "run": 1.3},
        "upper_factor": {"swim": 1.0, "bike": 0.1, "run": 0.1},
    },
    "chronic_stimulus_per_hour": {"swim": 72, "bike": 49, "run": 52},
    "acwr_max": 1.5,
    "acwr_soft": 1.3,
    "acwr_cost_weight": 1.0,
    "acwr_floor": {"overall": 160, "legs": 120, "upper": 100},
    "eps_fitness_minutes": {"swim": 1, "bike": 2, "run": 2},
    "eps_fatigue_boxes": {"overall": 15, "legs": 15, "upper": 5},
    "fitness_box_range_pct": {"slower": 5, "faster": 12},
    "search_eps_retries": 2,
    "reference_weekly_hours": {
        "ironman_70_3": {"swim": 2, "bike": 5, "run": 3},
        "marathon": {"run": 5},
        "half_marathon": {"run": 4},
        "10k": {"run": 3},
    },
    "beginner_z": -1.5,
    "race_carryover_z": {"ironman_70_3": {"swim": {"bike": 0.1, "run": 0.0}, "bike": {"run": 0.6}}},
}


def physio_config(**overrides: Any) -> Config:
    return load_config().with_values(PINNED | overrides)


@functools.lru_cache(maxsize=None)
def fixture_db_path() -> Path:
    """The synthetic events fixture, built once per process into a temp dir removed when the process exits."""
    directory = tempfile.mkdtemp(prefix="physio-fixture-")
    atexit.register(shutil.rmtree, directory, ignore_errors=True)
    path = Path(directory) / "events.sqlite"
    build_fixture_db(path, load_config())
    return path


@functools.lru_cache(maxsize=None)
def fixture_distributions(event_id: str, gender: str, age_group: str) -> EventDistributions:
    """The fixture database's distributions for one event and stratum, with the configured minimum counts."""
    config = physio_config()
    engine = open_db(fixture_db_path(), create=False)
    try:
        with Session(engine) as session:
            return get_event_distributions(session, event_id, Stratum(gender, age_group),
                                           min_n=config.value("events_min_n"),
                                           min_n_pooled=config.value("events_min_n_pooled"))
    finally:
        engine.dispose()


def physio_inputs(**profile_changes: Any) -> PlanInputs:
    """The example profile, with top-level changes, through prepare_inputs."""
    if not profile_changes:
        return _example_inputs()
    return _prepare(profile_changes)


@functools.lru_cache(maxsize=None)
def reported_inputs() -> PlanInputs:
    """The reported profile (cli/examples/profile_703_untrained.json) through prepare_inputs."""
    return _prepare_profile(json.loads(REPORTED_PROFILE.read_text()))


@functools.lru_cache(maxsize=None)
def reported_model() -> PhysioModelV1:
    return PhysioModelV1(reported_inputs(), physio_config())


def tri_model(**config_overrides: Any) -> PhysioModelV1:
    if not config_overrides:
        return _example_tri_model()
    return PhysioModelV1(physio_inputs(), physio_config(**config_overrides))


@functools.lru_cache(maxsize=None)
def marathon_model() -> PhysioModelV1:
    inputs = physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000)
    return PhysioModelV1(inputs, physio_config())


@functools.lru_cache(maxsize=None)
def _example_inputs() -> PlanInputs:
    return _prepare({})


@functools.lru_cache(maxsize=None)
def _example_tri_model() -> PhysioModelV1:
    return PhysioModelV1(physio_inputs(), physio_config())


def _prepare(profile_changes: dict[str, Any]) -> PlanInputs:
    return _prepare_profile(json.loads(EXAMPLE_PROFILE.read_text()) | profile_changes)


def _prepare_profile(data: dict[str, Any]) -> PlanInputs:
    profile = Profile.model_validate(data)
    engine = open_db(fixture_db_path(), create=False)
    try:
        with Session(engine) as session:
            return prepare_inputs(profile, session, physio_config(), load_catalogue())
    finally:
        engine.dispose()
