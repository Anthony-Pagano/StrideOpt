"""Engine PlanResult -> HTTP PlanResultOut (applied on read, never stored)."""

from __future__ import annotations

from collections.abc import Mapping

from api.schemas import (
    DayOut,
    EpsOut,
    FieldUsedOut,
    PlanResultOut,
    ProvenanceOut,
    SearchMetaOut,
    SegmentOut,
    WeekOut,
)
from optimiser.planning.result import PlanDay, PlanResult

REST = "rest"


def _label(day: PlanDay, index: int, sport: str) -> str:
    segments = day.segments_absolute
    if day.sport == "brick":
        return sport.capitalize()
    if len(segments) == 1:
        return day.name
    if index == 0:
        return "Warm-up"
    if index == len(segments) - 1:
        return "Cool-down"
    return day.name


def segment_rows(day: PlanDay) -> list[SegmentOut]:
    rows: list[SegmentOut] = []
    for i, s in enumerate(day.segments_absolute):
        rows.append(
            SegmentOut(
                label=_label(day, i, s.sport),
                duration_s=s.duration_s,
                distance_m=s.distance_m,
                target=s.target,
                repeats=s.repeats,
            )
        )
        if s.recovery_s > 0:
            rows.append(
                SegmentOut(
                    label="Recovery",
                    duration_s=s.recovery_s,
                    distance_m=None,
                    target="easy",
                    repeats=s.repeats,
                )
            )
    return rows


def _day(day: PlanDay) -> DayOut:
    if day.workout_id == REST:
        return DayOut(
            date=day.date, sport="rest", workout_id=None, name="Rest",
            duration_min=0, segments_absolute=[],
        )
    return DayOut(
        date=day.date, sport=day.sport, workout_id=day.workout_id, name=day.name,
        duration_min=day.duration_min, segments_absolute=segment_rows(day),
    )


def _eps(result: PlanResult, eps_minutes: Mapping[str, float]) -> EpsOut | None:
    meta = result.search_meta
    if meta.mode != "eps" or meta.eps_scale is None:
        return None
    sports = result.predicted_splits.keys()

    def minutes(sport: str) -> float | None:
        return eps_minutes[sport] * meta.eps_scale if sport in sports else None

    return EpsOut(
        swim_min=minutes("swim"), bike_min=minutes("bike"), run_min=minutes("run")
    )


def to_http_result(result: PlanResult, eps_minutes: Mapping[str, float]) -> PlanResultOut:
    m = result.search_meta
    return PlanResultOut(
        qualified=result.qualified,
        goal_seconds=result.goal_seconds,
        predicted_finish_seconds=result.predicted_finish_seconds,
        miss_seconds=result.miss_seconds,
        baseline_finish_seconds=result.baseline_finish_seconds,
        predicted_splits=dict(result.predicted_splits),
        total_fatigue_cost=result.total_fatigue_cost,
        days=[_day(d) for d in result.days],
        weekly_summary=[
            WeekOut(
                week_start=w.week_start, minutes_used=w.minutes_used,
                ceiling_minutes=w.ceiling_minutes,
            )
            for w in result.weekly_summary
        ],
        model_provenance=[
            ProvenanceOut(parameter=p.parameter, value=p.value, status=p.status, source=p.source)
            for p in result.model_provenance
        ],
        search_meta=SearchMetaOut(
            mode=m.mode, eps=_eps(result, eps_minutes), eps_scale=m.eps_scale,
            retries=m.retries, layers=m.layers, max_labels=m.max_labels,
            runtime_s=m.runtime_s,
        ),
        field=None if result.field is None else FieldUsedOut(**result.field.model_dump()),
    )
