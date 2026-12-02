"""The array interface a model offers so the search can advance a whole layer of states at once."""
from __future__ import annotations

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
    the same workout and no date. When ε gives more boxes than an int64 index can number, `box_count`
    raises `EpsTooFine` (a ValueError), so planning can fall back to the
    reference search."""

    def step_batch(self, states: np.ndarray, workout: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]: ...
    def box_index_batch(self, states: np.ndarray, eps: Any) -> np.ndarray: ...
    def box_count(self, eps: Any) -> int: ...
