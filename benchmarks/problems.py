"""The fixed benchmark instances. No random numbers."""

from __future__ import annotations

import contextlib
import dataclasses
import json
import tempfile
from collections.abc import Iterator, Sequence
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.events.db import open_db
from optimiser.events.fixture import build_fixture_db
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.model.toy import ToyEps, ToyModel, ToyWorkout
from optimiser.planning.plan import build_problem
from optimiser.profile.prepare import prepare_inputs
from optimiser.profile.schema import Profile
from optimiser.search.problem import SearchProblem

EXAMPLE_PROFILE = Path(__file__).resolve().parents[1] / "cli" / "examples" / "profile_703.json"
RACE_DATE = date(2027, 4, 25)
FIXTURE_PREFIX = "bench-fixture-"
# The toy instances' ε at scale s: boxes of 2·s fitness units and 2·s fatigue units.
TOY_EPS_PER_SCALE = 2.0


@contextlib.contextmanager
def fixture_db(path: str | Path | None = None) -> Iterator[Path]:
    """The synthetic events database: `path` when given, otherwise one built in a temporary directory
    that is removed when the block ends (also on an exception)."""
    if path is not None:
        yield Path(path)
        return
    with tempfile.TemporaryDirectory(prefix=FIXTURE_PREFIX) as tmp:
        db = Path(tmp) / "events.sqlite"
        build_fixture_db(db, load_config())
        yield db


def toy_eps(scale: float) -> ToyEps:
    return ToyEps(fitness=TOY_EPS_PER_SCALE * scale, fatigue=TOY_EPS_PER_SCALE * scale)


def toy_eps_boxes(scale: float | None) -> dict | None:
    """The box sizes a toy ε scale stands for, as the report prints them."""
    if scale is None:
        return None
    eps = toy_eps(scale)
    return {"fitness": eps.fitness, "fatigue": eps.fatigue}


def toy_problem(days: int, k: int) -> SearchProblem:
    model = ToyModel(fitness_decay=1, fatigue_decay=2, fatigue_cap=10, fitness_cap=40, base_time_s=20000,
                     seconds_per_fitness=30, race_fatigue_penalty_s=20, initial_fitness=5, initial_fatigue=0)
    workouts = (ToyWorkout("rest", 0, gain=0, load=0),) + tuple(
        ToyWorkout(f"w{i}", 15 * (1 + i % 8), gain=1 + i % 4, load=1 + i % 6) for i in range(1, k))
    return SearchProblem(model=model, workouts=workouts, start_date=date(2027, 1, 4), num_days=days,
                         ceiling_minutes=600, goal_seconds=20000 - 30 * 12,
                         initial_state=model.initial_state(None, None))


def spread_workouts(workouts: Sequence, k: int) -> tuple:
    """Rest plus `k − 1` workouts taken round-robin across the sport groups.

    The groups are the workouts' sports in the order they first appear in `workouts` (catalogue order);
    within a group the workouts keep catalogue order. Each round takes the next workout of every group
    that still has one, so k = 5 on the triathlon catalogue is rest plus the first bike, run, swim and
    brick workout. Deterministic: the same catalogue and k give the same list.
    """
    rest = [w for w in workouts if w.sport == "rest"]
    if len(rest) != 1:
        raise ValueError("the catalogue must hold exactly one rest workout")
    groups: dict[str, list] = {}
    for w in workouts:
        if w.sport != "rest":
            groups.setdefault(w.sport, []).append(w)
    available = sum(len(g) for g in groups.values())
    if not 1 <= k <= available + 1:
        raise ValueError(f"k must be between 1 and {available + 1}, got {k}")
    chosen = [rest[0]]
    rnd = 0
    while len(chosen) < k:
        for group in groups.values():
            if rnd < len(group) and len(chosen) < k:
                chosen.append(group[rnd])
        rnd += 1
    return tuple(chosen)


def workouts_by_sport(workouts: Sequence) -> dict[str, int]:
    """How many of `workouts` belong to each sport group (rest included), in first-appearance order."""
    counts: dict[str, int] = {}
    for w in workouts:
        counts[w.sport] = counts.get(w.sport, 0) + 1
    return counts


def physio_problem(days: int, k: int | None = None, profile_changes: dict | None = None,
                   workout_ids: tuple[str, ...] | list[str] | None = None,
                   db: str | Path | None = None) -> tuple[SearchProblem, PhysioModelV1]:
    """The example athlete over `days` days before the race; workouts: all, `k` spread across the sports
    (`spread_workouts`), or exactly `workout_ids` in the given order (rest first).

    `db` is the events fixture database; without it one is built in a temporary directory and removed
    as soon as the inputs are read."""
    if k is not None and workout_ids is not None:
        raise ValueError("give k or workout_ids, not both")
    changes = {"block_start_date": (RACE_DATE - timedelta(days=days)).isoformat(),
               "race_date": RACE_DATE.isoformat()} | (profile_changes or {})
    profile = Profile.model_validate(json.loads(EXAMPLE_PROFILE.read_text()) | changes)
    config = load_config()
    with fixture_db(db) as path:
        engine = open_db(path, create=False)
        try:
            with Session(engine) as session:
                inputs = prepare_inputs(profile, session, config, load_catalogue())
        finally:
            engine.dispose()
    if k is not None:
        inputs = dataclasses.replace(inputs, workouts=spread_workouts(inputs.workouts, k))
    if workout_ids is not None:
        by_id = {w.id: w for w in inputs.workouts}
        unknown = [wid for wid in workout_ids if wid not in by_id]
        if unknown:
            raise ValueError(f"unknown workout ids: {unknown}")
        inputs = dataclasses.replace(inputs, workouts=tuple(by_id[wid] for wid in workout_ids))
    model = PhysioModelV1(inputs, config)
    return build_problem(inputs, model, config), model
