"""HTTP request and response models."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from optimiser.profile.schema import Benchmarks, RecentWeeklyHours

GENDER_TO_ENGINE = {"male": "M", "female": "F"}
GENDER_FROM_ENGINE = {v: k for k, v in GENDER_TO_ENGINE.items()}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthOut(_Model):
    status: Literal["ok"]


class EventOut(_Model):
    id: str
    name: str
    event_type: str
    location: str
    sports: list[str]
    generic: bool
    field_source: str
    field_synthetic: bool
    field_races: int
    field_years: str


class StrataOut(_Model):
    genders: list[str]
    age_groups: list[str]


class ProfileRequest(_Model):
    goal_event_id: str
    goal_time_seconds: float = Field(gt=0)
    block_start_date: date
    race_date: date
    weekly_hours_ceiling: float = Field(gt=0, le=40)
    gender: Literal["male", "female"]
    age_group: str
    benchmarks: Benchmarks
    recent_weekly_hours: RecentWeeklyHours


class JobCreated(_Model):
    job_id: str


class SegmentOut(_Model):
    label: str
    duration_s: int | None
    distance_m: int | None
    target: str
    repeats: int


class DayOut(_Model):
    date: date
    sport: Literal["swim", "bike", "run", "brick", "rest"]
    workout_id: str | None
    name: str
    duration_min: int
    segments_absolute: list[SegmentOut]


class WeekOut(_Model):
    week_start: date
    minutes_used: int
    ceiling_minutes: int


class ProvenanceOut(_Model):
    parameter: str
    value: Any
    status: str
    source: str


class EpsOut(_Model):
    swim_min: float | None
    bike_min: float | None
    run_min: float | None


class SearchMetaOut(_Model):
    mode: str
    eps: EpsOut | None
    eps_scale: float | None
    retries: int
    layers: int
    max_labels: int
    runtime_s: float


class FieldUsedOut(_Model):
    """The race results a plan was computed against, recorded with the plan."""

    source: str
    synthetic: bool
    pooled: bool
    races: int
    years: str


class PlanResultOut(_Model):
    qualified: bool
    goal_seconds: float
    predicted_finish_seconds: float
    miss_seconds: float | None
    baseline_finish_seconds: float
    predicted_splits: dict[str, float]
    total_fatigue_cost: float
    days: list[DayOut]
    weekly_summary: list[WeekOut]
    model_provenance: list[ProvenanceOut]
    search_meta: SearchMetaOut
    field: FieldUsedOut | None = None  # None for a plan stored before the field was recorded


CapField = Literal["block_weeks", "weekly_hours"]


class RunRefusalOut(_Model):
    """A 422 from POST /api/plans/run: `field` names the input a deployment's cap refuses
    (block length or weekly hours) and is absent from every other 422."""

    detail: str
    field: CapField | None = None


class PlanRunOut(_Model):
    """A plan made inside the request (POST /api/plans/run)."""

    goal_event_id: str
    result: PlanResultOut


class JobStatusOut(_Model):
    job_id: str
    goal_event_id: str
    status: Literal["queued", "running", "done", "failed"]
    progress: float
    error: str | None
    result: PlanResultOut | None
