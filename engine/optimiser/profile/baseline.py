"""Baseline per sport: z of the athlete's starting estimate on the race's quantile curve (spec §5.2, §5.3)."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from optimiser.config.loader import Config, ConfigError
from optimiser.events.db import EventDistributions
from optimiser.events.quantiles import Z_MAX
from optimiser.events.types import EventType, Sport
from optimiser.model.readiness import Readiness, compute_readiness
from optimiser.profile.anchors import Anchors
from optimiser.profile.schema import RecentWeeklyHours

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
    z: float                             # day-0 z: potential_z - deficit_z - carryover_z (not clamped)
    split_s: float                       # always dist.z_to_time(z): the split the quantile curve gives for this z
    anchor: float
    extrapolated: bool
    clamped: bool                        # the benchmark, the missing-sport target or the day-0 z lies outside the curve's 1-99 % range
    benchmark_split_s: float | None      # the split model's prediction from the athlete's own anchor; None when extrapolated
    potential_z: float                   # what the benchmark (or the missing-benchmark rule) gives
    potential_split_s: float             # dist.z_to_time(potential_z)
    deficit_z: float                     # max(0, reference fitness - fitness now) for this sport
    carryover_z: float                   # race-day carry-over at day-0 fitness


@dataclass(frozen=True)
class Baseline:
    sports: Mapping[Sport, SportBaseline]
    anchors: Anchors
    readiness: Readiness

    def __post_init__(self) -> None:
        object.__setattr__(self, "sports", MappingProxyType(dict(self.sports)))


def compute_baseline(anchors: Anchors, distributions: EventDistributions, config: Config,
                     recent_weekly_hours: RecentWeeklyHours) -> Baseline:
    """Each sport's starting estimate: its potential (benchmark, or the missing-benchmark rule), less the
    shortfall of the athlete's recent training against the event's reference volume, less race-day
    carry-over from under-trained earlier legs (design sections 2, 3 and 5)."""
    event = distributions.event_type
    segs = distributions.segments
    readiness = compute_readiness(event, recent_weekly_hours, config)
    deficit = dict(zip(readiness.sports, readiness.deficit()))
    carryover = {s: float(c) for s, c in zip(readiness.sports, readiness.carryover_penalty(readiness.now))}
    reference = dict(zip(readiness.sports, readiness.reference))
    training_shortfall = dict(zip(readiness.sports, readiness.training_shortfall()))

    benchmarks: dict[Sport, tuple[float, float, bool]] = {}     # sport -> (benchmark split, potential z, clamped)
    for sport in event.sports:
        anchor = anchors.for_sport(sport)
        if anchor is not None:
            dist = segs[event.segment_for(sport)]
            benchmark = predicted_split_s(sport, anchor, event, config)
            clamped = benchmark < dist.quantiles[0] or benchmark > dist.quantiles[98]
            benchmarks[sport] = (benchmark, dist.time_to_z(benchmark), clamped)
    if not benchmarks:
        raise ValueError("at least one benchmark for a sport of the goal event is required")
    strongest = max(z for _, z, _ in benchmarks.values()) - config.value("missing_benchmark_z_penalty")
    beginner_z = config.value("beginner_z")

    result: dict[Sport, SportBaseline] = {}
    for sport in event.sports:
        dist = segs[event.segment_for(sport)]
        if sport in benchmarks:
            benchmark, potential_z, clamped = benchmarks[sport]
            anchor = anchors.for_sport(sport)
            potential_split = dist.z_to_time(potential_z)
        else:
            # from today's rule (strongest less the penalty) toward a beginner's potential, in proportion to how far
            # recent hours in this sport fall short of the event's reference hours for it (linear in hours, no
            # credit from other sports); never above today's rule (design section 3)
            z_target = strongest - training_shortfall[sport] * max(0.0, strongest - (beginner_z + reference[sport]))
            potential_split = dist.z_to_time(z_target)
            potential_z = dist.time_to_z(potential_split)
            benchmark, clamped = None, abs(z_target) > Z_MAX
            # the ability before race-day carry-over: workouts target what the athlete can do in training
            anchor = anchor_from_split_s(sport, dist.z_to_time(potential_z - deficit[sport]), event, config)
        z = potential_z - deficit[sport] - carryover[sport]
        result[sport] = SportBaseline(sport, z, dist.z_to_time(z), anchor, sport not in benchmarks,
                                      clamped or abs(z) > Z_MAX, benchmark, potential_z, potential_split,
                                      deficit[sport], carryover[sport])
    final = {s: (result[s].anchor if s in result else None) for s in ("bike", "run", "swim")}
    return Baseline(result, Anchors(final["bike"], final["run"], final["swim"]), readiness)
