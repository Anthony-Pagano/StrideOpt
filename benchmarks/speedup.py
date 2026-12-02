"""Benchmark 3: measured speed-up of the searches over brute force and over each other."""

from __future__ import annotations

import math

from benchmarks.scaling import search_row


def _same(a: dict, b: dict) -> bool:
    return (a["qualified"] == b["qualified"]
            and math.isclose(a["total_cost"], b["total_cost"], rel_tol=1e-9)
            and math.isclose(a["predicted_seconds"], b["predicted_seconds"], rel_tol=1e-9))


def _compare(name: str, first: dict, second: dict) -> dict:
    out = {"instance": name, "first": first, "second": second}
    missing = [r["engine"] for r in (first, second) if not r["ok"]]
    if missing:
        out |= {"ok": False, "note": "did not finish: " + ", ".join(missing), "ratio": None, "same_answer": None}
    else:
        out |= {"ok": True, "note": "", "ratio": first["runtime_s"] / second["runtime_s"],
                "same_answer": _same(first, second)}
    return out


def run(quick: bool, timeout_s: float) -> dict:
    def row(model, days, k, engine, scale=None):
        return search_row({"model": model, "days": days, "k": k, "engine": engine, "eps_scale": scale},
                          timeout_s)

    toy_d, toy_k = (5, 5) if quick else (7, 9)
    ph_d, ph_k = (3, 4) if quick else (6, 5)
    eps_d, eps_scale = (5, 2.0) if quick else (14, 1.0)
    rows = [
        _compare("toy_exact_vs_brute_force", row("toy", toy_d, toy_k, "brute_force"),
                 row("toy", toy_d, toy_k, "exact")),
        _compare("physio_exact_vs_brute_force", row("physio", ph_d, ph_k, "brute_force"),
                 row("physio", ph_d, ph_k, "exact")),
        _compare("physio_batch_vs_reference", row("physio", eps_d, None, "reference", eps_scale),
                 row("physio", eps_d, None, "batch", eps_scale)),
    ]
    return {"rows": rows}
