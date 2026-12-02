"""Baseline per sport: z of the athlete's predicted split on the race's quantile curve (spec §5.2, §5.3)."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from optimiser.config.loader import Config, ConfigError
from optimiser.events.db import EventDistributions
from optimiser.events.quantiles import Z_MAX
from optimiser.events.types import EventType, Sport
from optimiser.profile.anchors import Anchors

_SPEED_LO_MPS = 0.1  # bisection bracket, numerical bounds not a physiological constant
_SPEED_HI_MPS = 30.0
_BRACKET_TOL = 1e-9

_FRACTION_PARAM: Mapping[Sport, str] = {
    "bike": "bike_race_fraction_of_ftp",
    "run": "run_race_fraction_of_threshold_speed",
    "swim": "swim_race_fraction_of_css",
}


def bike_power_from_speed(speed_mps: float, model: Mapping[str, float]) -> float:
    drag = 0.5 * model["air_density_kg_m3"] * model["cda_m2"] * speed_mps**3
    rolling = model["crr"] * model["system_mass_kg"] * model["gravity_m_s2"] * speed_mps
    return (drag + rolling) / model["drivetrain_efficiency"]


def bike_speed_from_power(power_w: float, model: Mapping[str, float]) -> float:
    lo, hi = _SPEED_LO_MPS, _SPEED_HI_MPS
    if not (bike_power_from_speed(lo, model) <= power_w <= bike_power_from_speed(hi, model)):
        raise ValueError(f"power {power_w} W is outside the range the speed bracket can represent")
    while hi - lo >= _BRACKET_TOL:
        mid = (lo + hi) / 2
        if bike_power_from_speed(mid, model) < power_w:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _fraction(sport: Sport, event: EventType, config: Config) -> float:
    name = _FRACTION_PARAM[sport]
    table = config.value(name)
    if event.name not in table:
        raise ConfigError(f"{name} has no entry for event type {event.name!r}")
    return table[event.name]


def predicted_split_s(sport: Sport, anchor: float, event: EventType, config: Config) -> float:
    fraction = _fraction(sport, event, config)
    d = event.distance_m[sport]
    if sport == "bike":
        return d / bike_speed_from_power(anchor * fraction, config.value("bike_speed_model"))
    return d / (anchor * fraction)


def anchor_from_split_s(sport: Sport, split_s: float, event: EventType, config: Config) -> float:
    fraction = _fraction(sport, event, config)
    d = event.distance_m[sport]
    speed = d / split_s
    if sport == "bike":
        return bike_power_from_speed(speed, config.value("bike_speed_model")) / fraction
    return speed / fraction


@dataclass(frozen=True)
class SportBaseline:
    sport: Sport
    z: float
    split_s: float                       # always dist.z_to_time(z): the split the quantile curve gives for this z
    anchor: float
    extrapolated: bool
    clamped: bool                        # the athlete lies outside the curve's 1-99 % range for this sport
    benchmark_split_s: float | None      # the split model's prediction from the athlete's own anchor; None when extrapolated


@dataclass(frozen=True)
class Baseline:
    sports: Mapping[Sport, SportBaseline]
    anchors: Anchors

    def __post_init__(self) -> None:
        object.__setattr__(self, "sports", MappingProxyType(dict(self.sports)))


def compute_baseline(anchors: Anchors, distributions: EventDistributions, config: Config) -> Baseline:
    event = distributions.event_type
    segs = distributions.segments
    measured: dict[Sport, SportBaseline] = {}
    for sport in event.sports:
        anchor = anchors.for_sport(sport)
        if anchor is not None:
            dist = segs[event.segment_for(sport)]
            benchmark = predicted_split_s(sport, anchor, event, config)
            z = dist.time_to_z(benchmark)
            clamped = benchmark < dist.quantiles[0] or benchmark > dist.quantiles[98]
            measured[sport] = SportBaseline(sport, z, dist.z_to_time(z), anchor, False, clamped, benchmark)
    if not measured:
        raise ValueError("at least one benchmark for a sport of the goal event is required")
    z_target = max(s.z for s in measured.values()) - config.value("missing_benchmark_z_penalty")
    result: dict[Sport, SportBaseline] = {}
    for sport in event.sports:
        if sport in measured:
            result[sport] = measured[sport]
            continue
        dist = segs[event.segment_for(sport)]
        split = dist.z_to_time(z_target)
        result[sport] = SportBaseline(sport, dist.time_to_z(split), split,
                                      anchor_from_split_s(sport, split, event, config), True,
                                      abs(z_target) > Z_MAX, None)
    final = {s: (result[s].anchor if s in result else None) for s in ("bike", "run", "swim")}
    return Baseline(result, Anchors(final["bike"], final["run"], final["swim"]))
