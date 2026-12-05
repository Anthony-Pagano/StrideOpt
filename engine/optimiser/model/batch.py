"""The array interface a model offers so the search can advance a whole layer of states at once, and the
summation that lets array code reproduce the scalar code's built-in `sum` (decision M4-4)."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

import numpy as np


class EpsTooFine(ValueError):
    """ε divides the state space into more boxes than the batch search's int64 group key can number.

    The reference search (`dp.solve`) keys boxes by tuples and has no such limit, so a caller can
    fall back to it for this ε."""


@runtime_checkable
class BatchModel(Protocol):
    """A model the batch search can drive. `step_batch` takes no day, so a model may offer these methods
    only if its `step` does not depend on the day: the batch search steps every row of a layer with
    the same workout and no date. `layer_batch` gives, one row per state, what `step_batch` needs of the
    states whatever the workout; the search computes it once per layer and passes the rows it steps to
    `step_batch`, which must give the same result as with `layer` None. When ε gives more boxes than an
    int64 index can number, `box_count` raises `EpsTooFine` (a ValueError), so planning can fall back to
    the reference search. `prune_score_batch` is `prune_score` for every row, bit for bit: the ranking of
    keep="fittest"."""

    def layer_batch(self, states: np.ndarray) -> np.ndarray: ...
    def step_batch(self, states: np.ndarray, workout: Any,
                   layer: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]: ...
    def box_index_batch(self, states: np.ndarray, eps: Any) -> np.ndarray: ...
    def prune_score_batch(self, states: np.ndarray) -> np.ndarray: ...
    def box_count(self, eps: Any) -> int: ...


def python_sum(terms: Sequence[np.ndarray | float]) -> np.ndarray:
    """Elementwise `sum(terms)` exactly as CPython 3.12 sums floats: Neumaier compensated summation.

    The terms are added in order from 0.0 with a running compensation; the compensation is added at
    the end only when it is nonzero and finite (CPython's rule, so an infinite sum stays infinite).
    The first term's compensation step is skipped: from 0.0 it is exactly 0.0 for a finite term, and
    for an infinite or NaN one the total is infinite or NaN from then on, which the compensation never
    changes (it is only added when finite, and a finite number added to inf or NaN leaves it so).
    """
    if not terms:
        return np.asarray(0.0, dtype=np.float64)
    total: np.ndarray | float = 0.0 + terms[0]
    compensation: np.ndarray | float = 0.0
    with np.errstate(invalid="ignore", over="ignore"):      # inf terms: CPython is silent, so is this
        for x in terms[1:]:
            t = total + x
            compensation = compensation + np.where(np.abs(total) >= np.abs(x), (total - t) + x, (x - t) + total)
            total = t
        use = (compensation != 0.0) & np.isfinite(compensation)
        return np.asarray(np.where(use, total + compensation, total), dtype=np.float64)
