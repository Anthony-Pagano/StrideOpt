import logging
import os
import sqlite3
import time
import uuid
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace

import pytest
from api_fixtures import engine_profile_json, profile_body, sigint_ignored, wait_for
from fastapi.testclient import TestClient
from optimiser.config.loader import ConfigError
from optimiser.events.db import SYNTHETIC_SOURCE, DistributionNotFound

import api.main as main
import api.validation as validation
from api.jobs import JobStore
from api.main import create_app, job_done_callback
from api.schemas import JobCreated, PlanResultOut


# A finished plan as the jobs database stored it before plans recorded their field: no "field".
OLD_RESULT_JSON = (
    '{"qualified":false,"predicted_finish_seconds":19934.6,"goal_seconds":18000.0,'
    '"miss_seconds":1934.6,"baseline_finish_seconds":19413.6,'
    '"predicted_splits":{"swim":2000.0,"t1":200.0,"bike":10000.0,"t2":150.0,"run":7584.6},'
    '"total_fatigue_cost":0.6,"days":[{"date":"2027-01-04","workout_id":"bike_threshold_60",'
    '"name":"Threshold ride","sport":"bike","duration_min":60,"segments_absolute":[{"sport":"bike",'
    '"duration_s":3600,"distance_m":null,"repeats":1,"recovery_s":0,"target":"230 W"}]}],'
    '"weekly_summary":[{"week_start":"2027-01-04","minutes_used":60,"ceiling_minutes":600}],'
    '"model_provenance":[{"parameter":"catalogue","value":"v1","status":"decision","source":"x"}],'
    '"search_meta":{"mode":"exact","eps":null,"eps_scale":null,"retries":0,"layers":1,'
    '"max_labels":3,"runtime_s":0.01}}'
)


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
    assert body["result"]["field"] == {             # synthetic-703 has a curve of its own
        "source": SYNTHETIC_SOURCE, "synthetic": True, "pooled": False, "races": 1, "years": "2025",
    }


def test_strata_and_a_plan_for_a_generic_race(client):
    strata = client.get("/api/events/ironman_70_3/strata").json()
    assert strata["genders"] and strata["age_groups"]
    job_id = post_plan(client, profile_body(goal_event_id="ironman_70_3"))
    body = wait_for(client, job_id)
    assert body["status"] == "done", body
    result = PlanResultOut.model_validate(body["result"])
    assert len(result.days) == 7
    assert body["result"]["field"] == {             # the type's pooled curve
        "source": SYNTHETIC_SOURCE, "synthetic": True, "pooled": True, "races": 1, "years": "2025",
    }


def test_a_plan_stored_before_the_field_was_recorded_reads_with_no_field(client):
    store = client.app.state.store
    job_id = store.create(engine_profile_json(), time.time())
    assert store.start(job_id, time.time())
    assert store.finish_done(job_id, OLD_RESULT_JSON, time.time())
    r = client.get(f"/api/plans/{job_id}")
    assert r.status_code == 200
    result = r.json()["result"]
    assert result["field"] is None
    assert len(PlanResultOut.model_validate(result).days) == 1
    assert client.get(f"/api/plans/{job_id}/export.csv").status_code == 200


def test_status_names_the_race_for_a_queued_and_a_finished_job(client):
    # Created straight in the store after startup and never submitted: it stays queued.
    queued = client.app.state.store.create(
        engine_profile_json(goal_event_id="marathon"), time.time()
    )
    body = client.get(f"/api/plans/{queued}").json()
    assert body["status"] == "queued"
    assert body["goal_event_id"] == "marathon"

    done = post_plan(client, profile_body(goal_event_id="ironman_70_3"))
    body = wait_for(client, done)
    assert body["status"] == "done", body
    assert body["goal_event_id"] == "ironman_70_3"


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
            assert body["goal_event_id"] == "synthetic-703"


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


class BrokenPool:
    def __init__(self, *a, **k):
        pass

    def submit(self, *a, **k):
        raise BrokenProcessPool("a child process terminated abruptly")

    def shutdown(self, *a, **k):
        pass


def test_failed_submit_retry_fails_the_job(client, monkeypatch):
    # The pool is broken, and so is the replacement: the job fails rather than staying queued.
    monkeypatch.setattr(client.app.state.pool, "submit", BrokenPool().submit)
    monkeypatch.setattr(main, "ProcessPoolExecutor", BrokenPool)
    job_id = post_plan(client, profile_body())
    assert isinstance(client.app.state.pool, BrokenPool)
    body = client.get(f"/api/plans/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == "worker process stopped unexpectedly"


def test_dead_worker_during_shutdown_leaves_the_job_for_restart(api_settings):
    store = JobStore(api_settings.jobs_db)
    job_id = store.create(engine_profile_json(), time.time())
    future: Future = Future()
    future.set_exception(BrokenProcessPool())
    job_done_callback(store, job_id, shutting_down=lambda: True)(future)
    row = store.get(job_id)
    assert row.status == "queued"
    assert row.error is None


@pytest.mark.parametrize("exc", [KeyboardInterrupt(), SystemExit(1)])
def test_interrupted_worker_leaves_the_job_for_restart(api_settings, exc):
    store = JobStore(api_settings.jobs_db)
    job_id = store.create(engine_profile_json(), time.time())
    assert store.start(job_id, time.time())
    future: Future = Future()
    future.set_exception(exc)
    job_done_callback(store, job_id)(future)  # flag not set: the exception type decides
    row = store.get(job_id)
    assert row.status == "running"
    assert row.error is None


def test_pool_workers_ignore_sigint(client):
    assert client.app.state.pool.submit(sigint_ignored).result(timeout=60) is True


def test_shutdown_stops_a_running_job_and_restart_fails_it(api_settings):
    # eps_scale 2 on the full 111-day contract block takes well over 40 s to plan.
    slow = replace(api_settings, eps_scale=2.0, job_timeout_s=600.0)
    with TestClient(create_app(slow)) as c:
        job_id = post_plan(c, profile_body(race_date="2027-04-25"))
        deadline = time.monotonic() + 60
        while c.get(f"/api/plans/{job_id}").json()["status"] != "running":
            assert time.monotonic() < deadline, "job never started"
            time.sleep(0.1)
        t0 = time.monotonic()
    exit_s = time.monotonic() - t0
    assert exit_s < 5, f"shutdown took {exit_s:.1f} s"

    store = JobStore(slow.jobs_db)
    time.sleep(0.5)  # let the pool's manager thread process the killed worker
    row = store.get(job_id)
    assert row.status == "running"  # neither finished nor mislabelled as a dead worker
    assert row.error is None

    with TestClient(create_app(slow)) as c:
        body = c.get(f"/api/plans/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == "server restarted"


def test_shutdown_sets_the_flag_before_the_pool_stops(api_settings, monkeypatch):
    seen = []
    with TestClient(create_app(api_settings)) as c:
        app = c.app
        assert app.state.shutting_down is False
        pool = app.state.pool
        orig = pool.shutdown

        def spy(*a, **k):
            seen.append(app.state.shutting_down)
            orig(*a, **k)

        monkeypatch.setattr(pool, "shutdown", spy)
    assert seen == [True]


def test_broken_pool_is_replaced(client):
    old = client.app.state.pool
    dead = old.submit(os._exit, 1)
    with pytest.raises(BrokenProcessPool):
        dead.result(timeout=60)
    job_id = post_plan(client, profile_body())
    assert client.app.state.pool is not old
    body = wait_for(client, job_id)
    assert body["status"] == "done", body


def test_unexpected_error_is_a_json_500(api_settings, monkeypatch, caplog):
    def boom(*a, **k):
        raise ConfigError("x")

    monkeypatch.setattr(validation, "prepare_inputs", boom)
    with TestClient(create_app(api_settings), raise_server_exceptions=False) as c:
        with caplog.at_level(logging.ERROR, logger="api.main"):
            r = c.post("/api/plans", json=profile_body())
    assert r.status_code == 500
    assert r.json() == {"detail": "internal server error"}
    assert "ConfigError" not in r.text
    assert "ConfigError" in caplog.text
    assert job_count(api_settings) == 0


def test_unexpected_error_500_carries_cors_headers(api_settings, monkeypatch):
    def boom(*a, **k):
        raise ConfigError("x")

    monkeypatch.setattr(validation, "prepare_inputs", boom)
    with TestClient(create_app(api_settings), raise_server_exceptions=False) as c:
        r = c.post(
            "/api/plans", json=profile_body(), headers={"Origin": "http://localhost:5173"}
        )
    assert r.status_code == 500
    assert r.json() == {"detail": "internal server error"}
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_unexpected_error_traceback_is_logged_once(api_settings, monkeypatch, caplog):
    def boom(*a, **k):
        raise ConfigError("x")

    monkeypatch.setattr(validation, "prepare_inputs", boom)
    with TestClient(create_app(api_settings), raise_server_exceptions=False) as c:
        with caplog.at_level(logging.ERROR):
            c.post("/api/plans", json=profile_body())
    with_traceback = [rec for rec in caplog.records if rec.exc_info]
    assert [rec.name for rec in with_traceback] == ["api.main"]


def test_unexpected_error_does_not_reach_the_server(api_settings, monkeypatch):
    # The app answers the 500 itself; nothing is re-raised to the ASGI server (which would
    # log the traceback a second time).
    def boom(*a, **k):
        raise ConfigError("x")

    monkeypatch.setattr(validation, "prepare_inputs", boom)
    with TestClient(create_app(api_settings)) as c:  # raise_server_exceptions=True
        r = c.post("/api/plans", json=profile_body())
    assert r.status_code == 500
    assert r.json() == {"detail": "internal server error"}
