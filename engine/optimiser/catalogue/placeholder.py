"""Catalogue v1: the workout table and the placeholder stimulus/load formula (decision M2-8).

Run `uv run python -m optimiser.catalogue.placeholder` to rewrite catalogue_v1.json.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from optimiser.catalogue.schema import (
    Catalogue,
    FatigueLoad,
    Provenance,
    Segment,
    Stimulus,
    Workout,
)
from optimiser.config.loader import Config, load_config


def _p(minutes: float, pct: float, sport: str | None = None) -> Segment:
    """A plain part: `minutes` at `pct` % of threshold."""
    return Segment(duration_s=round(minutes * 60), intensity_pct_threshold=pct, sport=sport)


def _r(repeats: int, minutes: float, pct: float, rec_min: float) -> Segment:
    """`repeats` x (`minutes` at `pct` %, then `rec_min` minutes of recovery)."""
    return Segment(
        duration_s=round(minutes * 60),
        intensity_pct_threshold=pct,
        repeats=repeats,
        recovery_s=round(rec_min * 60),
    )


# (id, name, sport, total minutes, segments); rest is added first by build_catalogue_v1.
_TABLE: tuple[tuple[str, str, str, int, tuple[Segment, ...]], ...] = (
    ("bike_easy_45", "Easy ride", "bike", 45, (_p(45, 60),)),
    ("bike_easy_60", "Easy ride", "bike", 60, (_p(60, 60),)),
    ("bike_endurance_60", "Endurance ride", "bike", 60, (_p(60, 70),)),
    ("bike_endurance_90", "Endurance ride", "bike", 90, (_p(90, 70),)),
    ("bike_endurance_120", "Endurance ride", "bike", 120, (_p(120, 68),)),
    ("bike_long_150", "Long ride", "bike", 150, (_p(150, 68),)),
    ("bike_long_180", "Long ride", "bike", 180, (_p(180, 66),)),
    ("bike_long_240", "Long ride", "bike", 240, (_p(240, 65),)),
    ("bike_tempo_60", "Tempo ride", "bike", 60, (_p(15, 60), _p(30, 83), _p(15, 60))),
    ("bike_tempo_90", "Tempo intervals", "bike", 90, (_p(15, 60), _r(2, 25, 83, 5), _p(15, 60))),
    ("bike_sweetspot_75", "Sweet-spot intervals", "bike", 75, (_p(15, 60), _r(3, 12, 90, 4), _p(12, 60))),
    ("bike_threshold_60", "Threshold intervals", "bike", 60, (_p(15, 60), _r(3, 8, 100, 4), _p(9, 60))),
    ("bike_threshold_75", "Long threshold intervals", "bike", 75, (_p(15, 60), _r(2, 20, 98, 5), _p(10, 60))),
    ("bike_vo2_60", "VO2 intervals", "bike", 60, (_p(15, 60), _r(5, 4, 112, 4), _p(5, 60))),
    ("bike_race_pace_120", "Race-pace ride", "bike", 120, (_p(20, 62), _r(3, 25, 80, 5), _p(10, 60))),
    ("run_easy_30", "Easy run", "run", 30, (_p(30, 70),)),
    ("run_easy_45", "Easy run", "run", 45, (_p(45, 70),)),
    ("run_easy_60", "Easy run", "run", 60, (_p(60, 70),)),
    ("run_endurance_75", "Endurance run", "run", 75, (_p(75, 74),)),
    ("run_long_90", "Long run", "run", 90, (_p(90, 72),)),
    ("run_long_105", "Long run", "run", 105, (_p(105, 72),)),
    ("run_long_120", "Long run", "run", 120, (_p(120, 70),)),
    ("run_long_150", "Long run", "run", 150, (_p(150, 70),)),
    ("run_tempo_45", "Tempo run", "run", 45, (_p(10, 70), _p(25, 88), _p(10, 70))),
    ("run_tempo_60", "Tempo intervals", "run", 60, (_p(15, 70), _r(2, 15, 90, 3), _p(9, 70))),
    ("run_threshold_60", "Threshold intervals", "run", 60, (_p(15, 70), _r(4, 6, 100, 2), _p(13, 70))),
    ("run_vo2_45", "VO2 intervals", "run", 45, (_p(15, 70), _r(5, 3, 110, 2), _p(5, 70))),
    ("run_race_pace_75", "Race-pace run", "run", 75, (_p(15, 70), _r(3, 15, 86, 2), _p(9, 70))),
    ("swim_easy_30", "Easy swim", "swim", 30, (_p(30, 80),)),
    ("swim_easy_45", "Easy swim", "swim", 45, (_p(45, 80),)),
    ("swim_endurance_45", "Endurance swim", "swim", 45, (_p(5, 75), _p(35, 88), _p(5, 75))),
    ("swim_endurance_60", "Endurance swim", "swim", 60, (_p(10, 75), _p(45, 88), _p(5, 75))),
    ("swim_long_75", "Long swim", "swim", 75, (_p(10, 75), _p(60, 85), _p(5, 75))),
    ("swim_threshold_45", "CSS intervals", "swim", 45, (_p(10, 75), _r(6, 4, 100, 1), _p(5, 75))),
    ("swim_threshold_60", "CSS intervals", "swim", 60, (_p(10, 75), _r(8, 4, 100, 1), _p(10, 75))),
    ("swim_speed_45", "Speed intervals", "swim", 45, (_p(10, 75), _r(10, 1.5, 108, 1.5), _p(5, 75))),
    ("swim_race_pace_60", "Race-pace swim", "swim", 60, (_p(10, 75), _r(3, 12, 95, 2), _p(8, 75))),
    ("brick_60", "Short brick", "brick", 60, (_p(45, 70, "bike"), _p(15, 85, "run"))),
    ("brick_90", "Brick", "brick", 90, (_p(60, 75, "bike"), _p(30, 85, "run"))),
    ("brick_race_150", "Race-pace brick", "brick", 150, (_p(120, 78, "bike"), _p(30, 88, "run"))),
)

_PROVENANCE = Provenance(
    status="assumption",
    source="placeholder numbers from optimiser.catalogue.placeholder (decision M2-8); not fitted",
)


def placeholder_numbers(
    sport: str, segments: Sequence[Segment], config: Config
) -> tuple[Stimulus, FatigueLoad]:
    c = config.value("catalogue_placeholder")
    exponent = c["intensity_exponent"]
    rec = (c["recovery_intensity_pct"] / 100) ** exponent
    load = {"swim": 0.0, "bike": 0.0, "run": 0.0}
    for seg in segments:
        s = seg.sport if seg.sport is not None else sport
        if s not in load:
            raise ValueError(f"segment has no trainable sport (workout sport {sport!r})")
        assert seg.duration_s is not None, "v1 segments are time-based"
        load[s] += 100 * seg.repeats * (
            seg.duration_s / 3600 * (seg.intensity_pct_threshold / 100) ** exponent
            + seg.recovery_s / 3600 * rec
        )
    legs = sum(load[s] * c["leg_factor"][s] for s in load)
    upper = sum(load[s] * c["upper_factor"][s] for s in load)
    return (
        Stimulus(swim=round(load["swim"], 1), bike=round(load["bike"], 1), run=round(load["run"], 1)),
        FatigueLoad(overall=round(sum(load.values()), 1), legs=round(legs, 1), upper=round(upper, 1)),
    )


def build_catalogue_v1(config: Config) -> Catalogue:
    zero = (Stimulus(swim=0, bike=0, run=0), FatigueLoad(overall=0, legs=0, upper=0))
    workouts = [
        Workout(id="rest", name="Rest", sport="rest", segments=(), total_duration_min=0,
                stimulus=zero[0], fatigue_load=zero[1])
    ]
    for wid, name, sport, minutes, segments in _TABLE:
        stimulus, load = placeholder_numbers(sport, segments, config)
        workouts.append(
            Workout(id=wid, name=name, sport=sport, segments=segments,  # type: ignore[arg-type]
                    total_duration_min=minutes, stimulus=stimulus, fatigue_load=load)
        )
    return Catalogue(version="v1", provenance=_PROVENANCE, workouts=tuple(workouts))


def main() -> None:
    catalogue = build_catalogue_v1(load_config())
    text = json.dumps(catalogue.model_dump(mode="json", exclude_none=True), indent=1) + "\n"
    Path(__file__).with_name("catalogue_v1.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
