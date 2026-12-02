"""The fixed benchmark instances. No random numbers."""

from __future__ import annotations

import dataclasses
import functools
import json
import tempfile
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.events.db import open_db
from optimiser.events.fixture import build_fixture_db
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.model.toy import ToyModel, ToyWorkout
from optimiser.planning.plan import build_problem
from optimiser.profile.prepare import prepare_inputs
from optimiser.profile.schema import Profile
from optimiser.search.problem import SearchProblem

EXAMPLE_PROFILE = Path(__file__).resolve().parents[1] / "cli" / "examples" / "profile_703.json"
RACE_DATE = date(2027, 4, 25)


@functools.lru_cache(maxsize=None)
def fixture_db() -> Path:
    path = Path(tempfile.mkdtemp(prefix="bench-fixture-")) / "events.sqlite"
    build_fixture_db(path, load_config())
    return path


def toy_problem(days: int, k: int) -> SearchProblem:
    model = ToyModel(fitness_decay=1, fatigue_decay=2, fatigue_cap=10, fitness_cap=40, base_time_s=20000,
                     seconds_per_fitness=30, race_fatigue_penalty_s=20, initial_fitness=5, initial_fatigue=0)
    workouts = (ToyWorkout("rest", 0, gain=0, load=0),) + tuple(
        ToyWorkout(f"w{i}", 15 * (1 + i % 8), gain=1 + i % 4, load=1 + i % 6) for i in range(1, k))
    return SearchProblem(model=model, workouts=workouts, start_date=date(2027, 1, 4), num_days=days,
                         ceiling_minutes=600, goal_seconds=20000 - 30 * 12,
                         initial_state=model.initial_state(None, None))


def physio_problem(days: int, k: int | None = None, profile_changes: dict | None = None,
                   workout_ids: tuple[str, ...] | list[str] | None = None) -> tuple[SearchProblem, PhysioModelV1]:
    """The example athlete over `days` days before the race; workouts: all, the first `k`, or exactly
    `workout_ids` in the given order (rest first)."""
    if k is not None and workout_ids is not None:
        raise ValueError("give k or workout_ids, not both")
    changes = {"block_start_date": (RACE_DATE - timedelta(days=days)).isoformat(),
               "race_date": RACE_DATE.isoformat()} | (profile_changes or {})
    profile = Profile.model_validate(json.loads(EXAMPLE_PROFILE.read_text()) | changes)
    config = load_config()
    engine = open_db(fixture_db(), create=False)
    try:
        with Session(engine) as session:
            inputs = prepare_inputs(profile, session, config, load_catalogue())
    finally:
        engine.dispose()
    if k is not None:
        inputs = dataclasses.replace(inputs, workouts=inputs.workouts[:k])
    if workout_ids is not None:
        by_id = {w.id: w for w in inputs.workouts}
        unknown = [wid for wid in workout_ids if wid not in by_id]
        if unknown:
            raise ValueError(f"unknown workout ids: {unknown}")
        inputs = dataclasses.replace(inputs, workouts=tuple(by_id[wid] for wid in workout_ids))
    model = PhysioModelV1(inputs, config)
    return build_problem(inputs, model), model
