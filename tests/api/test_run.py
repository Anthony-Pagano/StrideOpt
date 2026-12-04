"""POST /api/plans/run: one plan planned inside the request."""

import logging
import threading
import time
from dataclasses import replace

import pytest
from api_fixtures import engine_profile_json, profile_body, wait_for
from fastapi.testclient import TestClient

import api.worker as worker
from api.jobs import JobStore
from api.main import create_app
from api.schemas import PlanResultOut, PlanRunOut
from optimiser.search.problem import NoFeasibleSchedule


def without_runtime(result: dict) -> dict:
    """The result with its wall-clock runtime removed: the one field two runs never share."""
    out = {**result, "search_meta": dict(result["search_meta"])}
    del out["search_meta"]["runtime_s"]
    return out


def test_run_returns_the_plan_a_job_returns(client):
    body = profile_body(goal_event_id="ironman_70_3")
    r = client.post("/api/plans", json=body)
    assert r.status_code == 202, r.text
    job = wait_for(client, r.json()["job_id"])
    assert job["status"] == "done", job

    r = client.post("/api/plans/run", json=body)
    assert r.status_code == 200, r.text
    run = PlanRunOut.model_validate(r.json()).model_dump(mode="json")
    assert set(run) == {"goal_event_id", "result"}
    assert run["goal_event_id"] == job["goal_event_id"] == "ironman_70_3"
    assert without_runtime(run["result"]) == without_runtime(job["result"])
    assert run["result"]["search_meta"]["eps_scale"] == 8


def test_run_validates_like_a_job(client):
    for changes, expected in [
        ({"race_date": "2027-01-10"}, "at least 1 full week"),
        ({"goal_event_id": "nope"}, "unknown goal_event_id 'nope'"),
        ({"gender": "M"}, "gender"),
    ]:
        job = client.post("/api/plans", json=profile_body(**changes))
        run = client.post("/api/plans/run", json=profile_body(**changes))
        assert run.status_code == job.status_code == 422
        assert expected in run.json()["detail"]
        assert run.json() == job.json()
    r = client.post(
        "/api/plans/run", content=b"{", headers={"content-type": "application/json"}
    )
    assert r.status_code == 422
    assert r.json() == {"detail": "request body is not valid JSON"}


def test_run_timeout_is_a_504(api_settings):
    with TestClient(create_app(replace(api_settings, run_timeout_s=0))) as c:
        r = c.post("/api/plans/run", json=profile_body())
    assert r.status_code == 504
    assert r.json() == {"detail": "planning took longer than 0 s"}


def test_no_feasible_schedule_is_a_422_with_the_jobs_text(client, api_settings, monkeypatch):
    def boom(*a, **k):
        raise NoFeasibleSchedule("merged away")

    monkeypatch.setattr(worker, "make_plan", boom)
    r = client.post("/api/plans/run", json=profile_body())
    assert r.status_code == 422
    # The same failure in a job (run in this process, so the patch applies to it too).
    store = JobStore(api_settings.jobs_db)
    job_id = store.create(engine_profile_json(), time.time())
    worker.run_job(job_id, api_settings)
    assert r.json() == {"detail": store.get(job_id).error}
    assert r.json() == {"detail": "no feasible schedule: merged away"}


def test_unexpected_engine_error_is_a_logged_json_500(client, monkeypatch, caplog):
    def boom(*a, **k):
        raise RuntimeError("secret internals")

    monkeypatch.setattr(worker, "make_plan", boom)
    with caplog.at_level(logging.ERROR, logger="api.main"):
        r = client.post("/api/plans/run", json=profile_body())
    assert r.status_code == 500
    assert r.json() == {"detail": "internal server error"}
    assert "secret internals" in caplog.text
    assert not client.app.state.run_lock.locked()  # an error releases the planner


def test_busy_planner_is_a_503(api_settings, monkeypatch):
    calls = []
    monkeypatch.setattr(worker, "make_plan", lambda *a, **k: calls.append(1))
    with TestClient(create_app(replace(api_settings, run_queue_s=0.05))) as c:
        lock: threading.Lock = c.app.state.run_lock
        assert lock.acquire(blocking=False)
        try:
            started = time.monotonic()
            r = c.post("/api/plans/run", json=profile_body())
            waited = time.monotonic() - started
        finally:
            lock.release()
    assert r.status_code == 503
    assert r.json() == {"detail": "the planner is busy; try again in a minute"}
    assert waited >= 0.05
    assert calls == []


def test_a_waiting_request_plans_once_the_planner_is_free(client):
    lock: threading.Lock = client.app.state.run_lock
    assert lock.acquire(blocking=False)
    threading.Timer(0.3, lock.release).start()
    r = client.post("/api/plans/run", json=profile_body())
    assert r.status_code == 200, r.text
    assert len(PlanResultOut.model_validate(r.json()["result"]).days) == 7


def test_planning_does_not_block_the_event_loop(client):
    """While one request holds the planner, the app still answers other requests."""
    lock: threading.Lock = client.app.state.run_lock
    assert lock.acquire(blocking=False)
    results = {}
    waiting = threading.Thread(
        target=lambda: results.setdefault("run", client.post("/api/plans/run", json=profile_body()))
    )
    waiting.start()
    try:
        time.sleep(0.2)
        assert waiting.is_alive()
        assert client.get("/api/health").status_code == 200
    finally:
        lock.release()
        waiting.join(timeout=60)
    assert results["run"].status_code == 200


@pytest.mark.parametrize("ext", ["csv", "ics"])
def test_run_result_exports(client, ext):
    result = client.post("/api/plans/run", json=profile_body()).json()["result"]
    r = client.post(f"/api/exports/plan.{ext}", json=result)
    assert r.status_code == 200
    assert r.headers["content-disposition"] == f'attachment; filename="strideopt-plan.{ext}"'
