"""Benchmarks 1 and 2: run time and memory against block length and catalogue size."""

from __future__ import annotations

from benchmarks.harness import linear_fit
from benchmarks.search_rows import search_row

FIELDS = ("runtime_s", "peak_rss_mb", "max_labels", "total_labels")


def _fit(rows: list[dict]) -> dict | None:
    done = [r for r in rows if r["ok"]]
    if len(done) < 3:
        return None
    fit = linear_fit([r["days"] for r in done], [r["runtime_s"] for r in done])
    if fit is None:
        return None
    slope, intercept, r2 = fit
    return {"slope": slope, "intercept": intercept, "r2": r2, "points": len(done)}


def run(quick: bool, timeout_s: float, fixture_db: str | None = None) -> dict:
    weeks = (1, 2) if quick else (8, 12, 16, 20, 24)

    def row(model: str, days: int, k: int | None, engine: str, scale: float | None = 1.0,
            job: str = "search") -> dict:
        return search_row({"model": model, "days": days, "k": k, "engine": engine, "eps_scale": scale},
                          timeout_s, fixture_db, job)

    physio = [row("physio", 7 * w, None, "batch") for w in weeks]
    toy = [row("toy", 7 * w, 9, "reference") for w in weeks]
    # the smallest row's instance built in the same kind of process, without the search
    baseline = {"physio": row("physio", 7 * weeks[0], None, "none", None, "build_only"),
                "toy": row("toy", 7 * weeks[0], 9, "none", None, "build_only")}
    cat_days, ks = (7, (3, 5)) if quick else (28, (5, 10, 20, 30, 41))
    catalogue = [row("physio", cat_days, k, "batch") for k in ks]
    return {"block_length_physio": {"rows": physio, "fit": _fit(physio), "without_search": baseline["physio"]},
            "block_length_toy": {"rows": toy, "fit": _fit(toy), "without_search": baseline["toy"]},
            "catalogue_size": {"rows": catalogue}}
