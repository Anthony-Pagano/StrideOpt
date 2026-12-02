"""Quantile curve mapping a race time to a z-score and back (faster => higher z)."""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from statistics import NormalDist

_N = NormalDist()
LEVELS: tuple[float, ...] = tuple(i / 100 for i in range(1, 100))
Z_MAX: float = _N.inv_cdf(0.99)


@dataclass(frozen=True)
class QuantileDistribution:
    quantiles: tuple[float, ...]

    def __post_init__(self) -> None:
        q = self.quantiles
        if len(q) != len(LEVELS):
            raise ValueError(f"need {len(LEVELS)} quantiles, got {len(q)}")
        if not all(math.isfinite(v) and v > 0 for v in q):
            raise ValueError("quantiles must be finite and > 0")
        if any(b < a for a, b in zip(q, q[1:])):
            raise ValueError("quantiles must be in non-decreasing order")

    @property
    def median(self) -> float:
        return self.quantiles[49]

    def time_to_z(self, t: float) -> float:
        if math.isnan(t):
            raise ValueError("t must not be NaN")
        q = self.quantiles
        if t <= q[0]:
            p = LEVELS[0]
        elif t >= q[-1]:
            p = LEVELS[-1]
        else:
            lo, hi = bisect_left(q, t), bisect_right(q, t)
            if hi > lo:  # equal to stored value(s): mean of their levels
                p = sum(LEVELS[lo:hi]) / (hi - lo)
            else:  # strictly between q[lo-1] and q[lo]
                a, b = q[lo - 1], q[lo]
                p = LEVELS[lo - 1] + (LEVELS[lo] - LEVELS[lo - 1]) * (t - a) / (b - a)
        return _N.inv_cdf(1 - p)

    def z_to_time(self, z: float) -> float:
        if math.isnan(z):
            raise ValueError("z must not be NaN")
        z = max(-Z_MAX, min(Z_MAX, z))
        pos = (1 - _N.cdf(z)) * 100 - 1  # index into quantiles, fractional
        pos = max(0.0, min(98.0, pos))
        i = min(int(pos), 97)
        f = pos - i
        a, b = self.quantiles[i], self.quantiles[i + 1]
        return min(b, max(a, a + (b - a) * f))

    def minutes_per_z(self, z: float) -> float:
        if math.isnan(z):
            raise ValueError("z must not be NaN")
        z = max(-Z_MAX, min(Z_MAX, z))
        lo = max(z - 0.1, -Z_MAX)
        hi = min(z + 0.1, Z_MAX)
        return (self.z_to_time(lo) - self.z_to_time(hi)) / (hi - lo) / 60
