"""Turn a profile into everything the model and search consume (spec §5, §6.3)."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from sqlalchemy.orm import Session

from optimiser.catalogue.schema import Catalogue, Workout
from optimiser.config.loader import Config
from optimiser.events.db import EventDistributions, get_event_distributions
from optimiser.events.types import EventType, Stratum
from optimiser.model.parameters import validate_parameters
from optimiser.profile.anchors import compute_anchors
from optimiser.profile.baseline import Baseline, compute_baseline
from optimiser.profile.schema import Profile


@dataclass(frozen=True)
class PlanInputs:
    profile: Profile
    event_type: EventType
    stratum: Stratum
    distributions: EventDistributions
    baseline: Baseline
    workouts: tuple[Workout, ...]
    transition_seconds: Mapping[str, float]
    baseline_finish_seconds: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "transition_seconds", MappingProxyType(dict(self.transition_seconds)))


def prepare_inputs(profile: Profile, session: Session, config: Config, catalogue: Catalogue) -> PlanInputs:
    stratum = Stratum(profile.gender, profile.age_group)
    dists = get_event_distributions(session, profile.goal_event_id, stratum,
                                    min_n=config.value("events_min_n"),
                                    min_n_pooled=config.value("events_min_n_pooled"))
    event = dists.event_type
    anchors = compute_anchors(profile.benchmarks, config)
    validate_parameters(tuple(event.sports), config)     # the baseline's steady-state fitness uses the model's parameters
    baseline = compute_baseline(anchors, dists, config, profile.recent_weekly_hours)
    transitions = {seg: dists.segments[seg].median for seg in event.transition_segments}
    finish = sum(s.split_s for s in baseline.sports.values()) + sum(transitions.values())
    return PlanInputs(profile, event, stratum, dists, baseline, catalogue.for_sports(event.sports),
                      transitions, finish)
