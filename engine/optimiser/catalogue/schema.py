"""Workout catalogue schema and loader (spec section 5.4)."""
from __future__ import annotations

import json
import math
from collections.abc import Collection
from importlib import resources
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from optimiser.config.loader import Status
from optimiser.events.types import Sport

_STRICT = ConfigDict(frozen=True, extra="forbid")
_BLOCK_S = 900
MAX_WORKOUTS = 255


class Segment(BaseModel):
    model_config = _STRICT

    duration_s: int | None = Field(default=None, gt=0)
    distance_m: int | None = Field(default=None, gt=0)
    intensity_pct_threshold: float = Field(gt=0, le=150, allow_inf_nan=False)
    repeats: int = Field(default=1, ge=1)
    recovery_s: int = Field(default=0, ge=0)
    sport: Sport | None = None

    @model_validator(mode="after")
    def _exactly_one_measure(self) -> Segment:
        if (self.duration_s is None) == (self.distance_m is None):
            raise ValueError("a segment must set exactly one of duration_s and distance_m")
        return self


class Stimulus(BaseModel):
    model_config = _STRICT

    swim: float = Field(ge=0, allow_inf_nan=False)
    bike: float = Field(ge=0, allow_inf_nan=False)
    run: float = Field(ge=0, allow_inf_nan=False)


class FatigueLoad(BaseModel):
    model_config = _STRICT

    overall: float = Field(ge=0, allow_inf_nan=False)
    legs: float = Field(ge=0, allow_inf_nan=False)
    upper: float = Field(ge=0, allow_inf_nan=False)


class Workout(BaseModel):
    model_config = _STRICT

    id: str
    name: str
    sport: Literal["swim", "bike", "run", "brick", "rest"]
    segments: tuple[Segment, ...]
    total_duration_min: int
    stimulus: Stimulus
    fatigue_load: FatigueLoad

    @property
    def duration_min(self) -> int:
        return self.total_duration_min

    @property
    def sports(self) -> tuple[Sport, ...]:
        if self.sport == "rest":
            return ()
        if self.sport == "brick":
            return ("bike", "run")
        return (self.sport,)

    def segment_sport(self, segment: Segment) -> Sport:
        if segment.sport is not None:
            return segment.sport
        if self.sport in ("rest", "brick"):
            raise ValueError(f"segment of workout {self.id!r} has no sport")
        return self.sport

    @model_validator(mode="after")
    def _check(self) -> Workout:
        if self.total_duration_min < 0 or self.total_duration_min % 15 != 0:
            raise ValueError(
                f"total_duration_min must be a non-negative multiple of 15, got {self.total_duration_min}"
            )
        if (self.sport == "rest") != (self.id == "rest"):
            raise ValueError("sport 'rest' and id 'rest' must go together")
        if self.sport == "rest":
            zero = (
                not self.segments
                and self.total_duration_min == 0
                and not any(self.stimulus.model_dump().values())
                and not any(self.fatigue_load.model_dump().values())
            )
            if not zero:
                raise ValueError(
                    "rest must have no segments, zero total_duration_min, zero stimulus and zero fatigue_load"
                )
            return self
        if self.total_duration_min < 15:
            raise ValueError("total_duration_min must be at least 15 for a non-rest workout")
        if not self.segments:
            raise ValueError("a non-rest workout needs at least one entry in segments")
        for seg in self.segments:
            if self.sport == "brick":
                if seg.sport not in ("bike", "run"):
                    raise ValueError("every brick segment must have sport bike or run")
            elif seg.sport is not None and seg.sport != self.sport:
                raise ValueError(f"segment sport {seg.sport!r} differs from workout sport {self.sport!r}")
        if self.sport == "brick":
            kinds = {seg.sport for seg in self.segments}
            if not {"bike", "run"} <= kinds:
                raise ValueError("a brick must contain at least one bike segment and one run segment")
        if self.fatigue_load.overall <= 0:
            raise ValueError("fatigue_load.overall must be positive for a non-rest workout")
        trained = set(self.sports)
        for s in trained:
            if getattr(self.stimulus, s) <= 0:
                raise ValueError(f"stimulus for {s} must be positive: workout trains {s}")
        for s in ("swim", "bike", "run"):
            if s not in trained and getattr(self.stimulus, s) != 0:
                raise ValueError(f"stimulus for {s} must be zero: workout does not train {s}")
        if all(seg.duration_s is not None for seg in self.segments):
            total_s = sum(seg.repeats * (seg.duration_s + seg.recovery_s) for seg in self.segments)
            rounded = math.ceil(total_s / _BLOCK_S) * _BLOCK_S
            if rounded != self.total_duration_min * 60:
                raise ValueError(
                    f"segments total {total_s} s (rounded up {rounded} s) "
                    f"does not match total_duration_min {self.total_duration_min}"
                )
        return self


class Provenance(BaseModel):
    model_config = _STRICT

    status: Status
    source: str = Field(min_length=1)


class Catalogue(BaseModel):
    model_config = _STRICT

    version: str
    provenance: Provenance
    workouts: tuple[Workout, ...]

    @model_validator(mode="after")
    def _check(self) -> Catalogue:
        n_rest = sum(1 for w in self.workouts if w.sport == "rest")
        if n_rest != 1:
            raise ValueError(f"catalogue must contain exactly one rest workout, found {n_rest}")
        if len(self.workouts) > MAX_WORKOUTS:
            raise ValueError(f"catalogue has {len(self.workouts)} workouts; at most {MAX_WORKOUTS} allowed")
        seen: set[str] = set()
        for w in self.workouts:
            if w.id in seen:
                raise ValueError(f"duplicate workout id {w.id!r}")
            seen.add(w.id)
        return self

    def for_sports(self, sports: Collection[Sport]) -> tuple[Workout, ...]:
        allowed = set(sports)
        rest = [w for w in self.workouts if w.sport == "rest"]
        others = [w for w in self.workouts if w.sport != "rest" and set(w.sports) <= allowed]
        return tuple(rest + others)

    def by_id(self, workout_id: str) -> Workout:
        for w in self.workouts:
            if w.id == workout_id:
                return w
        raise KeyError(f"unknown workout id {workout_id!r}")


def load_catalogue(path: Path | None = None) -> Catalogue:
    """Load and validate a catalogue; None means the packaged catalogue_v1.json."""
    if path is None:
        text = resources.files("optimiser.catalogue").joinpath("catalogue_v1.json").read_text(encoding="utf-8")
    else:
        text = Path(path).read_text(encoding="utf-8")
    return Catalogue.model_validate(json.loads(text))
