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
    kept: str | None = None      # the keep rule of the run the plan comes from (eps mode)
    runs: int = 1                # the ε runs started: 2 when the first plan missed the goal
    second_run_cut: bool = False # the second run hit its deadline and today's plan was kept


class FieldUsed(BaseModel):
    """The race results the plan's predictions were computed against."""
    model_config = _STRICT

    source: str          # the curve's source text
    synthetic: bool      # the synthetic fixture's source is among the curve's sources
    pooled: bool         # the event type's pooled curve, not the race's own
    races: int           # pooled: the type's specific races with results; own curve: 1
    years: str           # as stored, e.g. "2025" or "2015,2016,2017"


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
    field: FieldUsed | None = None             # None in a result stored before the field was recorded
