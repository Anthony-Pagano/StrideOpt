"""Readiness: how far an athlete's recent training is from what an event assumes (reference volume,
steady-state fitness levels, race-day carry-over from an under-trained earlier sport).

Imported by PhysioModelV1 and by the baseline, so it must not import either of them or the search.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from optimiser.config.loader import Config, ConfigError
from optimiser.events.types import EventType, Sport
from optimiser.model.response import gain_curve, steady_state_fitness
from optimiser.profile.schema import RecentWeeklyHours

_DAYS_PER_WEEK = 7


@dataclass(frozen=True)
class Readiness:
    sports: tuple[Sport, ...]                  # the event's sports, in race order
    now: tuple[float, ...]                     # steady-state fitness at the athlete's recent weekly hours
    reference: tuple[float, ...]               # steady-state fitness at the event's reference weekly hours
    carryover: tuple[tuple[float, ...], ...]   # carryover[earlier][later], z; 0.0 where nothing is configured
    recent_hours: tuple[float, ...]            # the athlete's recent weekly hours per sport
    reference_hours: tuple[float, ...]         # the event's reference weekly hours per sport

    def deficit(self) -> tuple[float, ...]:
        """max(0, reference - now) per sport."""
        return tuple(max(0.0, r - n) for r, n in zip(self.reference, self.now))

    def training_shortfall(self) -> tuple[float, ...]:
        """Per sport: max(0, 1 - recent hours / reference hours), 0.0 where the reference hours are 0.

        Linear in the sport's own hours; training in other sports gives no credit (design section 3).
        """
        return tuple(max(0.0, 1.0 - h / ref) if ref > 0.0 else 0.0
                     for h, ref in zip(self.recent_hours, self.reference_hours))

    def carryover_penalty(self, fitness: Sequence[float]) -> tuple[float, ...]:
        """Per sport s: sum over earlier sports t of carryover[t][s] * max(0, 1 - fitness[t] / reference[t])."""
        n = len(self.sports)
        if len(fitness) != n:
            raise ValueError(f"fitness has {len(fitness)} values but the event has {n} sports")
        shortfall = tuple(
            max(0.0, min(1.0, 1.0 - fitness[t] / self.reference[t])) if self.reference[t] > 0.0 else 0.0
            for t in range(n))
        return tuple(sum(self.carryover[t][s] * shortfall[t] for t in range(s)) for s in range(n))


def steady_state_levels(sports: tuple[Sport, ...], weekly_hours: Mapping[str, float],
                        config: Config) -> tuple[float, ...]:
    """Steady-state fitness per sport at the given weekly hours (a sport not listed counts as 0 hours).

    Performs the operations PhysioModelV1._set_initial_state performs, in the same order.
    """
    transfer = config.value("transfer")
    tau = config.value("fitness_tau_days")
    returns = config.value("diminishing_returns")
    per_hour = float(config.value("recent_training")["stimulus_per_hour"])
    daily = tuple(float(weekly_hours.get(s, 0.0)) / _DAYS_PER_WEEK * per_hour for s in sports)
    effective = tuple(sum(float(transfer[t][s]) * daily[i] for i, t in enumerate(sports)) for s in sports)
    return tuple(
        steady_state_fitness(gain_curve(returns, s), math.exp(-1.0 / float(tau[s])), effective[j])
        for j, s in enumerate(sports))


def _number(value: Any, name: str, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ConfigError(f"{name} for {where} must be a finite number, got {value!r}")
    return float(value)


def _reference_hours(event: EventType, config: Config) -> dict[str, float]:
    table = config.value("reference_weekly_hours")
    entry = table.get(event.name) if isinstance(table, dict) else None
    if not isinstance(entry, dict):
        raise ConfigError(f"reference_weekly_hours has no entry for event type {event.name!r}")
    hours = {}
    for sport in event.sports:
        if sport not in entry:
            raise ConfigError(f"reference_weekly_hours for {event.name!r} has no entry for sport {sport!r}")
        value = _number(entry[sport], "reference_weekly_hours", f"{event.name!r} {sport!r}")
        if value < 0.0:
            raise ConfigError(f"reference_weekly_hours for {event.name!r} {sport!r} must not be negative, got {value:g}")
        hours[sport] = value
    for sport in entry:
        if sport not in event.sports:
            raise ConfigError(f"reference_weekly_hours for {event.name!r} names {sport!r}, which is not a sport of the event")
    return hours


def _carryover(event: EventType, config: Config) -> tuple[tuple[float, ...], ...]:
    sports = event.sports
    n = len(sports)
    matrix = [[0.0] * n for _ in range(n)]
    table = config.value("race_carryover_z")
    if not isinstance(table, dict):
        raise ConfigError(f"race_carryover_z must be a mapping from event type to carry-over, got {table!r}")
    entry = table.get(event.name, {})
    if not isinstance(entry, dict):
        raise ConfigError(f"race_carryover_z for {event.name!r} must be a mapping")
    for earlier, row in entry.items():
        if earlier not in sports:
            raise ConfigError(f"race_carryover_z for {event.name!r}: {earlier!r} is not a sport of the event")
        if not isinstance(row, dict):
            raise ConfigError(
                f"race_carryover_z for {event.name!r} {earlier!r} must be a mapping from later sport to z, got {row!r}")
        for later, value in row.items():
            if later not in sports:
                raise ConfigError(f"race_carryover_z for {event.name!r}: {later!r} is not a sport of the event")
            if sports.index(later) <= sports.index(earlier):
                raise ConfigError(
                    f"race_carryover_z for {event.name!r}: {earlier!r} to {later!r} must go from an earlier "
                    f"sport to a later one")
            z = _number(value, "race_carryover_z", f"{event.name!r} {earlier!r} to {later!r}")
            if z < 0.0:
                raise ConfigError(
                    f"race_carryover_z for {event.name!r} {earlier!r} to {later!r} must not be negative, got {z:g}")
            matrix[sports.index(earlier)][sports.index(later)] = z
    return tuple(tuple(row) for row in matrix)


def compute_readiness(event: EventType, recent_weekly_hours: RecentWeeklyHours, config: Config) -> Readiness:
    """Readiness for the event; raises ConfigError for a configuration that cannot be used."""
    _number(config.value("beginner_z"), "beginner_z", "the starting estimate")
    sports = tuple(event.sports)
    reference_hours = _reference_hours(event, config)
    carryover = _carryover(event, config)
    recent_hours = {s: float(getattr(recent_weekly_hours, s)) for s in sports}
    now = steady_state_levels(sports, recent_hours, config)
    reference = steady_state_levels(sports, reference_hours, config)
    for t, sport in enumerate(sports):
        if reference[t] <= 0.0 and any(carryover[t]):
            raise ConfigError(
                f"race_carryover_z for {event.name!r} starts from {sport!r}, whose reference fitness is 0 "
                f"(reference_weekly_hours gives it no training)")
    return Readiness(sports, now, reference, carryover, tuple(recent_hours[s] for s in sports),
                     tuple(reference_hours[s] for s in sports))
