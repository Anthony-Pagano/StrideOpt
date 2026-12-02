"""Benchmark 3: measured speed-up of the searches over brute force and over each other."""

from __future__ import annotations

import math

from benchmarks.search_rows import search_row

REL_TOL = 1e-9      # agreement of cost and predicted time between two engines (floating point, not modelling)


def _same_values(a: dict, b: dict) -> bool:
    return (a["qualified"] == b["qualified"]
            and math.isclose(a["total_cost"], b["total_cost"], rel_tol=REL_TOL)
            and math.isclose(a["predicted_seconds"], b["predicted_seconds"], rel_tol=REL_TOL))


def compare(name: str, first: dict, second: dict, same_algorithm: bool) -> dict:
    """Two engines on one instance. `same_values`: qualified, total cost and predicted time agree (cost and
    time to REL_TOL); `same_schedule`: identical workout ids. Engines that implement the same algorithm
    give the same answer only when both hold; for different algorithms the two are reported separately
    (`same_answer` is then None). The ratio is None when engine B's timer read zero."""
    out = {"instance": name, "first": first, "second": second, "same_algorithm": same_algorithm}
    missing = [r["engine"] for r in (first, second) if not r["ok"]]
    if missing:
        return out | {"ok": False, "note": "did not finish: " + ", ".join(missing), "ratio": None,
                      "same_values": None, "same_schedule": None, "same_answer": None}
    values, schedule = _same_values(first, second), first["schedule"] == second["schedule"]
    return out | {"ok": True, "note": "",
                  "ratio": first["runtime_s"] / second["runtime_s"] if second["runtime_s"] > 0 else None,
                  "same_values": values, "same_schedule": schedule,
                  "same_answer": (values and schedule) if same_algorithm else None}


def run(quick: bool, timeout_s: float, fixture_db: str | None = None) -> dict:
    def row(model, days, k, engine, scale=None):
        return search_row({"model": model, "days": days, "k": k, "engine": engine, "eps_scale": scale},
                          timeout_s, fixture_db)

    toy_d, toy_k = (5, 5) if quick else (7, 9)
    ph_d, ph_k = (3, 4) if quick else (6, 5)
    eps_d, eps_scale = (5, 2.0) if quick else (14, 1.0)
    rows = [
        compare("toy_exact_vs_brute_force", row("toy", toy_d, toy_k, "brute_force"),
                row("toy", toy_d, toy_k, "exact"), same_algorithm=False),
        compare("physio_exact_vs_brute_force", row("physio", ph_d, ph_k, "brute_force"),
                row("physio", ph_d, ph_k, "exact"), same_algorithm=False),
        compare("physio_batch_vs_reference", row("physio", eps_d, None, "reference", eps_scale),
                row("physio", eps_d, None, "batch", eps_scale), same_algorithm=True),
    ]
    return {"rows": rows}
