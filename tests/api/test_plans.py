import sqlite3
import time
import uuid
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool

import pytest
from api_fixtures import engine_profile_json, profile_body, wait_for
from fastapi.testclient import TestClient
from optimiser.events.db import DistributionNotFound

import api.main as main
import api.validation as validation
from api.jobs import JobStore
from api.main import create_app, job_done_callback
from api.schemas import JobCreated, PlanResultOut


def post_plan(client, body) -> str:
    r = client.post("/api/plans", json=body)
    assert r.status_code == 202, r.text
    return JobCreated.model_validate(r.json()).job_id


def job_count(settings) -> int:
    con = sqlite3.connect(settings.jobs_db)
    try:
        return con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    finally:
        con.close()


def test_contract_example_profile_runs_to_done(client):
    job_id = post_plan(client, profile_body(race_date="2027-04-25"))
    body = wait_for(client, job_id)
    assert body["status"] == "done", body
    assert body["progress"] == 1.0
    assert body["error"] is None
    result = PlanResultOut.model_validate(body["result"])
    assert len(result.days) == 111
    assert result.search_meta.eps_scale == 8


def test_status_progression(client):
    job_id = post_plan(client, profile_body())
    seen: list[dict] = []
    wait_for(client, job_id, seen=seen)
    order = ["queued", "running", "done"]
    statuses = [b["status"] for b in seen]
    assert set(statuses) <= set(order), statuses
    ranks = [order.index(s) for s in statuses]
    assert ranks == sorted(ranks), statuses
    assert statuses[-1] == "done"
    assert all(0 <= b["progress"] <= 1 for b in seen)
    assert all(b["result"] is None for b in seen[:-1])


def _unplannable(monkeypatch):
    def boom(*a, **k):
        raise DistributionNotFound("no 'total' distribution for this stratum")

    monkeypatch.setattr(validation, "prepare_inputs", boom)


@pytest.mark.parametrize(
    "changes,expected,patch",
    [
        # Task 3 rules (check_profile)
        ({"race_date": "2027-01-04"}, "race_date must be after block_start_date", None),
        ({"race_date": "2027-01-10"}, "at least 1 full week", None),
        ({"race_date": "2028-01-04"}, "at most 52 weeks", None),
        ({"goal_event_id": "nope"}, "unknown goal_event_id 'nope'", None),
        ({"benchmarks": {}}, "at least one benchmark", None),
        ({"benchmarks": {"bike": {}}}, "ftp_watts or twenty_min_power_watts", None),
        ({"age_group": "29-31"}, "age_group", None),
        ({}, "no 'total' distribution for this stratum", _unplannable),
        # schema rules (ProfileRequest)
        ({"weekly_hours_ceiling": 0}, "weekly_hours_ceiling", None),
        ({"weekly_hours_ceiling": 41}, "weekly_hours_ceiling", None),
        ({"goal_time_seconds": 0}, "goal_time_seconds", None),
        ({"gender": "M"}, "gender", None),
    ],
    ids=[
        "race-before-start", "block-too-short", "block-too-long", "unknown-event",
        "no-benchmark", "engine-benchmark-rule", "unknown-age-group", "unplannable-stratum",
        "ceiling-0", "ceiling-41", "goal-0", "gender-M",
    ],
)
def test_post_422_cases(client, api_settings, monkeypatch, changes, expected, patch):
    if patch is not None:
        patch(monkeypatch)
    r = client.post("/api/plans", json=profile_body(**changes))
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert isinstance(detail, str)
    assert expected in detail
    assert job_count(api_settings) == 0


@pytest.mark.parametrize("job_id", [str(uuid.uuid4()), "not-a-uuid"])
def test_unknown_job_is_404(client, job_id):
    r = client.get(f"/api/plans/{job_id}")
    assert r.status_code == 404
    assert isinstance(r.json()["detail"], str)


def test_restart_marks_unfinished_failed(api_settings):
    store = JobStore(api_settings.jobs_db)
    queued = store.create(engine_profile_json(), time.time())
    running = store.create(engine_profile_json(), time.time())
    assert store.start(running, time.time())
    with TestClient(create_app(api_settings)) as c:
        for job_id in (queued, running):
            body = c.get(f"/api/plans/{job_id}").json()
            assert body["status"] == "failed"
            assert body["error"] == "server restarted"
            assert body["result"] is None


def test_jobs_survive_restart(api_settings):
    with TestClient(create_app(api_settings)) as c:
        job_id = post_plan(c, profile_body())
        first = wait_for(c, job_id)
    assert first["status"] == "done", first
    with TestClient(create_app(api_settings)) as c:
        r = c.get(f"/api/plans/{job_id}")
    assert r.status_code == 200
    assert r.json() == first


def test_read_side_timeout(client, api_settings):
    assert api_settings.job_timeout_s == 60
    store = JobStore(api_settings.jobs_db)
    job_id = store.create(engine_profile_json(), time.time())
    assert store.start(job_id, time.time() - 1000)
    body = client.get(f"/api/plans/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == "timed out after 60 s"


def test_running_job_within_limit_is_left_alone(client, api_settings):
    store = JobStore(api_settings.jobs_db)
    job_id = store.create(engine_profile_json(), time.time())
    assert store.start(job_id, time.time() - 60)  # past the timeout but inside the grace
    body = client.get(f"/api/plans/{job_id}").json()
    assert body["status"] == "running"
    assert body["error"] is None


def test_dead_worker_fails_the_job(api_settings):
    store = JobStore(api_settings.jobs_db)
    job_id = store.create(engine_profile_json(), time.time())
    future: Future = Future()
    future.set_exception(BrokenProcessPool())
    job_done_callback(store, job_id)(future)
    row = store.get(job_id)
    assert row.status == "failed"
    assert row.error == "worker process stopped unexpectedly"


def test_done_callback_leaves_finished_and_cancelled_jobs_alone(api_settings):
    store = JobStore(api_settings.jobs_db)
    ok = store.create(engine_profile_json(), time.time())
    future: Future = Future()
    future.set_result(None)
    job_done_callback(store, ok)(future)
    assert store.get(ok).status == "queued"

    # Cancelled at shutdown: left queued for the next startup to fail as "server restarted".
    cancelled = store.create(engine_profile_json(), time.time())
    future = Future()
    assert future.cancel()
    job_done_callback(store, cancelled)(future)
    assert store.get(cancelled).status == "queued"


def test_failed_submit_fails_the_job(client, api_settings, monkeypatch):
    def broken(*a, **k):
        raise BrokenProcessPool("a child process terminated abruptly")

    monkeypatch.setattr(client.app.state.pool, "submit", broken)
    job_id = post_plan(client, profile_body())
    body = client.get(f"/api/plans/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == "worker process stopped unexpectedly"


def test_startup_failure_releases_the_events_engine(api_settings, monkeypatch):
    class SpyEngine:
        disposed = False

        def dispose(self):
            self.disposed = True

    spy = SpyEngine()
    monkeypatch.setattr(main, "open_db", lambda *a, **k: spy)

    def no_store(*a, **k):
        raise RuntimeError("jobs db unusable")

    monkeypatch.setattr(main, "JobStore", no_store)
    with pytest.raises(RuntimeError, match="jobs db unusable"):
        with TestClient(create_app(api_settings)):
            pass
    assert spy.disposed
