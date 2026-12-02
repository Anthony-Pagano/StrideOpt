"""Shared fixtures for data-layer tests."""


def linear_quantiles(lo: float, hi: float) -> tuple[float, ...]:
    """99 evenly spaced quantiles: lo + (hi - lo) * i / 100 for i = 1..99."""
    return tuple(lo + (hi - lo) * i / 100 for i in range(1, 100))
