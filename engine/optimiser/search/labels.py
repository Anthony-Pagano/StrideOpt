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
