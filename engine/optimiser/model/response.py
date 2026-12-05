"""Diminishing-returns gain curves and the steady-state fitness they imply."""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from optimiser.config.loader import ConfigError

FAMILIES: tuple[str, ...] = ("exponential", "power", "logistic")

_BRACKET_TOLERANCE = 1e-12


@dataclass(frozen=True)
class GainCurve:
    family: str
    gain_per_stimulus: float       # k
    scale_z: float                 # phi
    power_exponent: float          # p
    logistic_midpoint_z: float     # m

    def gain(self, stimulus: float, fitness: float) -> float:
        """Fitness added by `stimulus` at current `fitness` (both >= 0)."""
        if stimulus == 0.0:
            return 0.0
        base = self.gain_per_stimulus * stimulus
        if self.family == "exponential":
            return base * math.exp(-fitness / self.scale_z)
        if self.family == "power":
            return base * (1.0 + fitness / self.scale_z) ** -self.power_exponent
        x = (fitness - self.logistic_midpoint_z) / self.scale_z
        if x >= 0.0:
            e = math.exp(-x)
            return base * e / (1.0 + e)
        return base / (1.0 + math.exp(x))

    def gain_batch(self, stimulus: float, fitness: np.ndarray) -> np.ndarray | float:
        """`gain(stimulus, f)` for every f in `fitness`, with the scalar formulas."""
        if stimulus == 0.0:
            return 0.0
        base = self.gain_per_stimulus * stimulus
        if self.family == "exponential":
            return base * np.exp(-fitness / self.scale_z)
        if self.family == "power":
            return base * (1.0 + fitness / self.scale_z) ** -self.power_exponent
        x = (fitness - self.logistic_midpoint_z) / self.scale_z
        e = np.exp(-np.abs(x))          # exp(-x) where x >= 0, exp(x) where x < 0: the two scalar branches
        return np.where(x >= 0.0, base * e / (1.0 + e), base / (1.0 + e))

    def max_slope(self, stimulus: float) -> float:
        """sup over fitness >= 0 of -d gain / d fitness."""
        base = self.gain_per_stimulus * stimulus
        if self.family == "exponential":
            return base / self.scale_z
        if self.family == "power":
            return base * self.power_exponent / self.scale_z
        return base / (4.0 * self.scale_z)


def gain_curve(params: Mapping[str, Any], sport: str) -> GainCurve:
    """Build and validate the curve for `sport` from the `diminishing_returns` value."""
    def bad(why: str) -> ConfigError:
        return ConfigError(f"diminishing_returns for {sport}: {why}")

    family = params["family"]
    if family not in FAMILIES:
        raise bad(f"unknown family {family!r}; expected one of {FAMILIES}")
    k = float(params["gain_per_stimulus"][sport])
    phi = float(params["scale_z"][sport])
    p = float(params["power_exponent"])
    m = float(params["logistic_midpoint_z"][sport])
    for name, v in (("gain_per_stimulus", k), ("scale_z", phi), ("power_exponent", p),
                    ("logistic_midpoint_z", m)):
        if not math.isfinite(v):
            raise bad(f"{name} must be finite, got {v}")
    if phi <= 0:
        raise bad(f"scale_z must be positive, got {phi}")
    if p <= 0:
        raise bad(f"power_exponent must be positive, got {p}")
    if k < 0:
        raise bad(f"gain_per_stimulus must be non-negative, got {k}")
    return GainCurve(family, k, phi, p, m)


def steady_state_fitness(curve: GainCurve, decay: float, daily_stimulus: float) -> float:
    """The f >= 0 solving f * (1 - decay) = curve.gain(daily_stimulus, f)."""
    if not 0.0 < decay < 1.0:
        raise ValueError(f"decay must be in (0, 1), got {decay}")
    if daily_stimulus < 0.0:
        raise ValueError(f"daily_stimulus must be >= 0, got {daily_stimulus}")
    if daily_stimulus == 0.0:
        return 0.0
    lo, hi = 0.0, curve.gain(daily_stimulus, 0.0) / (1.0 - decay)
    if not math.isfinite(hi):
        raise ValueError("steady-state fitness is not finite for this curve and stimulus")
    while hi - lo >= _BRACKET_TOLERANCE:
        mid = 0.5 * (lo + hi)
        if mid <= lo or mid >= hi:  # bracket cannot shrink further in floating point
            break
        if mid * (1.0 - decay) < curve.gain(daily_stimulus, mid):
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)
