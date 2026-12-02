"""Shared fixtures for data-layer tests."""


def linear_quantiles(lo: float, hi: float) -> tuple[float, ...]:
    """99 evenly spaced quantiles: lo + (hi - lo) * i / 100 for i = 1..99."""
    return tuple(lo + (hi - lo) * i / 100 for i in range(1, 100))


def sample_distributions(event_type_name: str):
    """EventDistributions for stratum M/30-34 built from linear quantile curves."""
    from optimiser.events.db import EventDistributions
    from optimiser.events.quantiles import QuantileDistribution
    from optimiser.events.types import Stratum, event_type

    et = event_type(event_type_name)
    ranges = {"swim": (1500, 3500), "t1": (120, 620), "bike": (7500, 13500), "t2": (100, 500),
              "run": (5000, 10000), "total": (16000, 26000) if len(et.sports) > 1 else (9000, 19000)}
    segments = {s: QuantileDistribution(linear_quantiles(*ranges[s])) for s in et.segments}
    return EventDistributions(event_id="sample", event_type=et, stratum=Stratum("M", "30-34"),
                              segments=segments, pooled=False, n=300, source="test", years="2025")
