from collections.abc import Sequence
from typing import Any, NamedTuple

from optimiser.model.interface import AthleteModel


class Candidate[S](NamedTuple):
    state: S
    week_units: int     # 15-min units used so far this calendar week
    cost: float
    parent: int         # index into the previous layer's survivors
    code: int           # workout code


def prune_exact[S](cands: list[Candidate[S]], model: AthleteModel) -> list[Candidate[S]]:
    """Drop a label only if another label with the same week_units dominates it at cost <= its own."""
    buckets: dict[int, list[int]] = {}
    for i, cand in enumerate(cands):
        buckets.setdefault(cand.week_units, []).append(i)
    keep: set[int] = set()
    for indices in buckets.values():
        kept: list[int] = []
        for i in sorted(indices, key=lambda j: (cands[j].cost, j)):
            if not any(model.dominates(cands[k].state, cands[i].state) for k in kept):
                # an equal-cost kept label that i dominates is itself dominated (cost <= its cost)
                kept = [k for k in kept
                        if not (cands[k].cost == cands[i].cost
                                and model.dominates(cands[i].state, cands[k].state))]
                kept.append(i)
        keep.update(kept)
    return [cand for i, cand in enumerate(cands) if i in keep]


def prune_eps[S](cands: list[Candidate[S]], model: AthleteModel, eps: Any) -> list[Candidate[S]]:
    """Keep the cheapest label per (week_units, box); ties keep the earlier one. States stay exact."""
    best: dict[tuple, int] = {}
    for i, cand in enumerate(cands):
        key = (cand.week_units, model.box_key(cand.state, eps))
        j = best.get(key)
        if j is None or cand.cost < cands[j].cost:
            best[key] = i
    keep = set(best.values())
    return [cand for i, cand in enumerate(cands) if i in keep]


def final_pick(times: Sequence[float], costs: Sequence[float], goal_seconds: float,
               tolerance: float) -> tuple[int, bool]:
    """The final selection of spec §7.5: (index of the chosen label, whether it reaches the goal).

    A label that reaches the goal: the least cost among those. Otherwise the least cost among the labels
    within `tolerance` (relative) of the fastest. Ties go to the faster, then to the first label; at
    tolerance 0 this is the best-time label, ties to the lower cost (spec §2).
    """
    qualifying = [i for i, t in enumerate(times) if t <= goal_seconds]
    if qualifying:
        return min(qualifying, key=lambda i: (costs[i], times[i])), True
    limit = min(times) * (1.0 + tolerance)
    near = [i for i, t in enumerate(times) if t <= limit]
    return min(near, key=lambda i: (costs[i], times[i])), False
