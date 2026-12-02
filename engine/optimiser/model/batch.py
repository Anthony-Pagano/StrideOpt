"""The array interface a model offers so the search can advance a whole layer of states at once."""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

import numpy as np


@runtime_checkable
class BatchModel(Protocol):
    def step_batch(self, states: np.ndarray, workout: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]: ...
    def box_index_batch(self, states: np.ndarray, eps: Any) -> np.ndarray: ...
    def box_count(self, eps: Any) -> int: ...
