"""One search measurement as a flat report row (shared by the scaling and speed-up benchmarks)."""

from __future__ import annotations

from benchmarks.harness import measure
from benchmarks.problems import toy_eps_boxes

RESULT_FIELDS = ("max_labels", "total_labels", "qualified", "predicted_seconds", "total_cost", "schedule",
                 "schedules_evaluated", "workouts", "workouts_by_sport")


def instance_fields(params: dict) -> dict:
    """The instance description a row carries whether or not the measurement finished."""
    row = {"model": params["model"], "days": params["days"], "k": params["k"], "engine": params["engine"],
           "eps_scale": params["eps_scale"]}
    if params["model"] == "toy":
        row["eps_boxes"] = toy_eps_boxes(params["eps_scale"])
    return row


def search_row(params: dict, timeout_s: float, fixture_db: str | None = None, job: str = "search") -> dict:
    """One measurement as a flat row: the instance description, ok, note, and the measured fields.

    `fixture_db` is passed to the worker so it does not build the events database inside the measurement;
    it is not recorded in the row."""
    sent = params | ({"fixture_db": fixture_db} if fixture_db is not None else {})
    m = measure(job, sent, timeout_s)
    row = instance_fields(params) | {"ok": m.ok, "note": m.note}
    row["runtime_s"], row["peak_rss_mb"] = (m.runtime_s, m.peak_rss_mb) if m.ok else (None, None)
    for key in RESULT_FIELDS:
        row[key] = m.result.get(key) if m.ok else None
    return row
