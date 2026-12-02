"""Absolute targets for catalogue workouts."""

from __future__ import annotations

from dataclasses import dataclass

from optimiser.catalogue.schema import Workout
from optimiser.events.types import Sport
from optimiser.profile.anchors import Anchors


@dataclass(frozen=True)
class AbsoluteSegment:
    sport: Sport
    duration_s: int | None
    distance_m: int | None
    repeats: int
    recovery_s: int
    target: str


def _pace(seconds: float, unit: str) -> str:
    minutes, secs = divmod(round(seconds), 60)
    return f"{minutes}:{secs:02d}/{unit}"


def format_target(sport: Sport, intensity_pct: float, anchor: float) -> str:
    level = anchor * intensity_pct / 100
    if sport == "bike":
        return f"{round(level)} W"
    if sport == "run":
        return _pace(1000 / level, "km")
    return _pace(100 / level, "100m")


def absolute_segments(workout: Workout, anchors: Anchors) -> tuple[AbsoluteSegment, ...]:
    out = []
    for seg in workout.segments:
        sport = workout.segment_sport(seg)
        anchor = anchors.for_sport(sport)
        if anchor is None:
            raise ValueError(f"no {sport} anchor: workout {workout.id!r} needs a {sport} benchmark")
        out.append(AbsoluteSegment(
            sport, seg.duration_s, seg.distance_m, seg.repeats, seg.recovery_s,
            format_target(sport, seg.intensity_pct_threshold, anchor)))
    return tuple(out)
