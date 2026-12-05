"""Chronic load: the training per sport that would sustain a state's fitness, and what it implies
(training-load rules design, "Units"; spec §6.3): weekly minutes, and the steady-state fatigue the
acute:chronic ratio divides by.

Per sport, the steady state f·(1 − λ) = gain(E, f) is inverted to the effective daily stimulus E; the
transfer matrix is then solved for each sport's own daily stimulus d (E_s = Σ_t transfer[t][s] · d_t).
Where that solution would need negative training in one sport of a coupled pair, that sport's own
stimulus is 0 and its partner sustains its own fitness alone: the partner then gives the first sport at
least its fitness through transfer. Both results are non-decreasing in every fitness (decision TL-2).

The scalar and array versions perform the same operations in the same order (sums through
`python_sum`), so they agree bit for bit where the array search compares (decision M4-4).

Imported by PhysioModelV1; must not import it or the search.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

import numpy as np

from optimiser.config.loader import ConfigError
from optimiser.model.batch import python_sum
from optimiser.model.response import GainCurve

_DAYS_PER_WEEK = 7
_MINUTES_PER_HOUR = 60.0
# The effective stimulus is capped here. Where the gain underflows to 0 the inversion gives +inf, and two
# infinite stimuli in a coupled pair would solve to inf − inf = NaN, so the floor would be picked and the
# denominator would drop. The cap is non-decreasing, and the solve and the sums stay finite under it.
_MAX_EFFECTIVE = 1e300


class ChronicLoad:
    """The chronic-load conversions for one model's sports and components.

    `transfer[t][s]` is the share of sport t's stimulus that counts for sport s (the config's order:
    from, to); `fatigue_factor[c][t]` is the share of sport t's stimulus that loads component c.
    """

    def __init__(self, sports: Sequence[str], fitness_decay: Sequence[float], curves: Sequence[GainCurve],
                 transfer: Sequence[Sequence[float]], relief: float, components: Sequence[str],
                 fatigue_decay: Sequence[float], fatigue_factor: Mapping[str, Sequence[float]],
                 stimulus_per_hour: Sequence[float]) -> None:
        self._n = len(sports)
        self._keep = tuple(1.0 - lam for lam in fitness_decay)          # 1 − λ_s
        self._curves = tuple(curves)
        self._relief = relief
        self._factors = tuple(tuple(fatigue_factor[c]) for c in components)
        self._clear = tuple(1.0 - mu for mu in fatigue_decay)          # 1 − μ_c
        # weekly minutes per unit of own daily stimulus: 7 days · 60 minutes / stimulus per hour
        self._minutes = tuple(_DAYS_PER_WEEK * _MINUTES_PER_HOUR / rate for rate in stimulus_per_hour)
        # a[s][t]: the coefficient of sport t's own stimulus in sport s's effective stimulus
        a = tuple(tuple(float(transfer[t][s]) for t in range(self._n)) for s in range(self._n))
        self._singles, self._pairs = _blocks(tuple(sports), a)
        self._diagonal = tuple(a[s][s] for s in range(self._n))
        self._pair_terms = tuple((i, j, a[i][i], a[i][j], a[j][i], a[j][j], a[i][i] * a[j][j] - a[i][j] * a[j][i])
                                 for i, j in self._pairs)
        for i, j, a_ii, a_ij, a_ji, a_jj, det in self._pair_terms:
            if not det > 0.0:
                raise ConfigError(
                    f"transfer between {sports[i]} and {sports[j]}: the chronic load needs "
                    f"transfer[{sports[i]}][{sports[i]}] · transfer[{sports[j]}][{sports[j]}] above "
                    f"transfer[{sports[i]}][{sports[j]}] · transfer[{sports[j]}][{sports[i]}], got {det:g}")
            weights = [("weekly minutes", self._minutes)] + [
                (f"{c} fatigue", f) for c, f in zip(components, self._factors)]
            for what, w in weights:
                # d_i = (a_jj E_i − a_ij E_j) / det and d_j = (a_ii E_j − a_ji E_i) / det, so Σ w_t d_t
                # rises with E_i and E_j only if both coefficients are non-negative
                if w[i] * a_jj - w[j] * a_ji < 0.0 or w[j] * a_ii - w[i] * a_ij < 0.0:
                    raise ConfigError(
                        f"transfer between {sports[i]} and {sports[j]}: the chronic {what} would fall as "
                        f"fitness rises (the acute:chronic limit needs it non-decreasing), so the model "
                        f"would not be monotone")

    # ---- scalar ---------------------------------------------------------------------------

    def _effective(self, fitness: Sequence[float]) -> list[float]:
        """Per sport, the effective daily stimulus whose steady state is this fitness (0 at fitness ≤ 0)."""
        out = []
        for f, keep, curve in zip(fitness, self._keep, self._curves):
            if f > 0.0:
                g = curve.gain(1.0, f)                  # gain per unit of stimulus at f
                e = f * keep / g if g > 0.0 else math.inf
                out.append(e if e < _MAX_EFFECTIVE else _MAX_EFFECTIVE)
            else:
                out.append(0.0)
        return out

    def _own(self, effective: Sequence[float]) -> list[float]:
        """Per sport, the own daily stimulus that gives this effective stimulus (see the module docstring)."""
        own = [0.0] * self._n
        for i in self._singles:
            own[i] = effective[i] / self._diagonal[i]
        for i, j, a_ii, a_ij, a_ji, a_jj, det in self._pair_terms:
            e_i, e_j = effective[i], effective[j]
            d_i = (a_jj * e_i - a_ij * e_j) / det
            d_j = (a_ii * e_j - a_ji * e_i) / det
            if d_i < 0.0:
                d_i, d_j = 0.0, e_j / a_jj
            elif d_j < 0.0:
                d_i, d_j = e_i / a_ii, 0.0
            own[i], own[j] = d_i, d_j
        return own

    def weekly_minutes(self, fitness: Sequence[float]) -> float:
        """The weekly minutes, over all sports, that would sustain this fitness."""
        own = self._own(self._effective(fitness))
        return sum(d * m for d, m in zip(own, self._minutes))

    def steady_fatigue(self, fitness: Sequence[float]) -> tuple[float, ...]:
        """Per component, the steady-state fatigue of the training that would sustain this fitness.

        Each sport's effective stimulus is relieved by 1 + relief · its fitness before the transfer is
        solved (decision TL-3), so this is non-decreasing in every fitness.
        """
        effective = self._effective(fitness)
        relieved = [e / (1.0 + self._relief * f) if f > 0.0 else 0.0 for e, f in zip(effective, fitness)]
        own = self._own(relieved)
        return tuple(sum(d * k for d, k in zip(own, factor)) / clear
                     for factor, clear in zip(self._factors, self._clear))

    # ---- arrays: the scalar operations above, applied to columns ----------------------------

    def _effective_batch(self, fitness: np.ndarray) -> list[np.ndarray]:
        out = []
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            for i, (keep, curve) in enumerate(zip(self._keep, self._curves)):
                f = fitness[:, i]
                g = curve.gain_batch(1.0, f)
                e = np.where(g > 0.0, f * keep / g, np.inf)
                e = np.where(e < _MAX_EFFECTIVE, e, _MAX_EFFECTIVE)
                out.append(np.where(f > 0.0, e, 0.0))
        return out

    def _own_batch(self, effective: Sequence[np.ndarray]) -> list[np.ndarray]:
        own: list[np.ndarray] = [np.zeros_like(effective[0]) for _ in range(self._n)]
        with np.errstate(invalid="ignore"):
            for i in self._singles:
                own[i] = effective[i] / self._diagonal[i]
            for i, j, a_ii, a_ij, a_ji, a_jj, det in self._pair_terms:
                e_i, e_j = effective[i], effective[j]
                d_i = (a_jj * e_i - a_ij * e_j) / det
                d_j = (a_ii * e_j - a_ji * e_i) / det
                neg_i = d_i < 0.0
                neg_j = ~neg_i & (d_j < 0.0)
                own[i] = np.where(neg_i, 0.0, np.where(neg_j, e_i / a_ii, d_i))
                own[j] = np.where(neg_i, e_j / a_jj, np.where(neg_j, 0.0, d_j))
        return own

    def weekly_minutes_batch(self, fitness: np.ndarray) -> np.ndarray:
        """`weekly_minutes` for every row of `fitness` (one column per sport)."""
        own = self._own_batch(self._effective_batch(fitness))
        return python_sum([d * m for d, m in zip(own, self._minutes)])

    def steady_fatigue_batch(self, fitness: np.ndarray) -> list[np.ndarray]:
        """`steady_fatigue` for every row of `fitness`: one array per component."""
        effective = self._effective_batch(fitness)
        with np.errstate(divide="ignore", invalid="ignore"):
            relieved = [np.where(fitness[:, i] > 0.0, e / (1.0 + self._relief * fitness[:, i]), 0.0)
                        for i, e in enumerate(effective)]
        own = self._own_batch(relieved)
        return [python_sum([d * k for d, k in zip(own, factor)]) / clear
                for factor, clear in zip(self._factors, self._clear)]


def _blocks(sports: tuple[str, ...], a: tuple[tuple[float, ...], ...]) -> tuple[tuple[int, ...],
                                                                                 tuple[tuple[int, int], ...]]:
    """Split the sports into those with no transfer to or from another sport and coupled pairs.

    The inversion is proven monotone for pairs only (decision TL-2), so a sport exchanging transfer with
    two others is refused; every event type today has at most one coupled pair (bike and run).
    """
    n = len(sports)
    for s in range(n):
        if not a[s][s] > 0.0:
            raise ConfigError(f"transfer[{sports[s]}][{sports[s]}] must be greater than 0 for the chronic load, "
                              f"got {a[s][s]:g}")
    partners = [[t for t in range(n) if t != s and (a[s][t] > 0.0 or a[t][s] > 0.0)] for s in range(n)]
    for s in range(n):
        if len(partners[s]) > 1:
            names = ", ".join(sports[t] for t in partners[s])
            raise ConfigError(
                f"transfer: {sports[s]} exchanges transfer with {names}; the chronic load handles transfer "
                f"between at most two sports")
    singles = tuple(s for s in range(n) if not partners[s])
    pairs = tuple((s, partners[s][0]) for s in range(n) if partners[s] and s < partners[s][0])
    return singles, pairs
