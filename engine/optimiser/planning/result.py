"""The finished plan: what make_plan returns and the CLI writes out."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict

_STRICT = ConfigDict(frozen=True, extra="forbid")


class SegmentTarget(BaseModel):
    model_config = _STRICT

    sport: str
    duration_s: int | None
    distance_m: int | None
    repeats: int
    recovery_s: int
    target: str


class PlanDay(BaseModel):
    model_config = _STRICT

    date: date
    workout_id: str
    name: str
    sport: str
    duration_min: int
    segments_absolute: tuple[SegmentTarget, ...]


class WeekSummary(BaseModel):
    model_config = _STRICT

    week_start: date
    minutes_used: int
    ceiling_minutes: int


class ProvenanceEntry(BaseModel):
    model_config = _STRICT

    parameter: str
    value: Any
    status: str
    source: str


class SearchSummary(BaseModel):
    model_config = _STRICT

    mode: str
    eps: str | None
    eps_scale: float | None
    retries: int
    layers: int
    max_labels: int
    runtime_s: float


class PlanResult(BaseModel):
    model_config = _STRICT

    qualified: bool
    predicted_finish_seconds: float
    goal_seconds: float
    miss_seconds: float | None                 # predicted − goal when not qualified, else None
    baseline_finish_seconds: float
    predicted_splits: dict[str, float]         # model.race_splits of the final state
    total_fatigue_cost: float
    days: tuple[PlanDay, ...]
    weekly_summary: tuple[WeekSummary, ...]
    model_provenance: tuple[ProvenanceEntry, ...]
    search_meta: SearchSummary
