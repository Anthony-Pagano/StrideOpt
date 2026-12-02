"""Benchmarks 1 and 2: run time and memory against block length and catalogue size."""

from __future__ import annotations

from benchmarks.harness import linear_fit, measure

FIELDS = ("runtime_s", "peak_rss_mb", "max_labels", "total_labels")


def search_row(params: dict, timeout_s: float) -> dict:
    """One measurement as a flat row: the instance description, ok, note, and the measured fields."""
    m = measure("search", params, timeout_s)
    row = {"model": params["model"], "days": params["days"], "k": params["k"], "engine": params["engine"],
           "eps_scale": params["eps_scale"], "ok": m.ok, "note": m.note}
    row["runtime_s"], row["peak_rss_mb"] = (m.runtime_s, m.peak_rss_mb) if m.ok else (None, None)
    for key in ("max_labels", "total_labels", "qualified", "predicted_seconds", "total_cost",
                "schedules_evaluated"):
        row[key] = m.result.get(key) if m.ok else None
    return row


def _fit(rows: list[dict]) -> dict | None:
    done = [r for r in rows if r["ok"]]
    if len(done) < 3:
        return None
    slope, intercept, r2 = linear_fit([r["days"] for r in done], [r["runtime_s"] for r in done])
    return {"slope": slope, "intercept": intercept, "r2": r2, "points": len(done)}


def run(quick: bool, timeout_s: float) -> dict:
    weeks = (1, 2) if quick else (8, 12, 16, 20, 24)
    physio = [search_row({"model": "physio", "days": 7 * w, "k": None, "engine": "batch", "eps_scale": 1.0},
                         timeout_s) for w in weeks]
    toy = [search_row({"model": "toy", "days": 7 * w, "k": 9, "engine": "reference", "eps_scale": 1.0},
                      timeout_s) for w in weeks]
    cat_days, ks = (7, (3, 5)) if quick else (28, (5, 10, 20, 30, 41))
    catalogue = [search_row({"model": "physio", "days": cat_days, "k": k, "engine": "batch", "eps_scale": 1.0},
                            timeout_s) for k in ks]
    return {"block_length_physio": {"rows": physio, "fit": _fit(physio)},
            "block_length_toy": {"rows": toy, "fit": _fit(toy)},
            "catalogue_size": {"rows": catalogue}}
