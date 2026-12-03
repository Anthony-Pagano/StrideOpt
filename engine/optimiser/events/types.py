"""Event-type registry and athlete strata."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Mapping

Sport = Literal["swim", "bike", "run"]
GENDERS: tuple[str, ...] = ("M", "F")
AGE_GROUPS: tuple[str, ...] = (
    "18-24", "25-29", "30-34", "35-39", "40-44", "45-49",
    "50-54", "55-59", "60-64", "65-69", "70+",
)


@dataclass(frozen=True)
class Stratum:
    gender: str
    age_group: str

    def __post_init__(self) -> None:
        if self.gender not in GENDERS:
            raise ValueError(f"gender {self.gender!r} not in {GENDERS}")
        if self.age_group not in AGE_GROUPS:
            raise ValueError(f"age_group {self.age_group!r} not in {AGE_GROUPS}")


@dataclass(frozen=True)
class EventType:
    name: str
    sports: tuple[Sport, ...]
    segments: tuple[str, ...]
    distance_m: Mapping[Sport, float]
    display_name: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "distance_m", MappingProxyType(dict(self.distance_m)))

    def segment_for(self, sport: Sport) -> str:
        if sport not in self.sports:
            raise ValueError(f"sport {sport!r} is not part of event type {self.name!r}")
        return sport if len(self.sports) > 1 else "total"

    @property
    def transition_segments(self) -> tuple[str, ...]:
        return ("t1", "t2") if len(self.sports) > 1 else ()


def _single(name: str, distance: float, display_name: str) -> EventType:
    return EventType(name, ("run",), ("total",), {"run": distance}, display_name)


EVENT_TYPES: Mapping[str, EventType] = MappingProxyType({
    t.name: t
    for t in (
        EventType(
            "ironman_70_3",
            ("swim", "bike", "run"),
            ("swim", "t1", "bike", "t2", "run", "total"),
            {"swim": 1900.0, "bike": 90000.0, "run": 21097.5},
            "70.3 triathlon",
        ),
        _single("marathon", 42195.0, "Marathon"),
        _single("half_marathon", 21097.5, "Half marathon"),
        _single("10k", 10000.0, "10 km"),
    )
})


def event_type(name: str) -> EventType:
    try:
        return EVENT_TYPES[name]
    except KeyError:
        raise ValueError(f"unknown event type {name!r}; known: {sorted(EVENT_TYPES)}") from None
