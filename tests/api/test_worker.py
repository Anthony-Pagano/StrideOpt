import logging
import sqlite3
import time
from concurrent.futures import Future
from dataclasses import replace

import pytest
from api_fixtures import engine_profile_json
from physio_fixtures import fixture_db_path

import api.worker as worker
from api.jobs import JobStore
from api.main import job_done_callback
from api.mapping import to_http_result
from api.settings import Settings
from optimiser.config.loader import load_config
from optimiser.catalogue.schema import load_catalogue
from optimiser.profile.schema import Profile
from optimiser.planning.result import PlanResult
from optimiser.search.problem import NoFeasibleSchedule


@pytest.fixture
def settings(tmp_path):
    return Settings(
        events_db=fixture_db_path(), jobs_db=tmp_path / "jobs.sqlite3",
        max_workers=1, job_timeout_s=60.0, eps_scale=8.0,
    )


@pytest.fixture
def store(settings):
    return JobStore(settings.jobs_db)


def new_job(store):
    return store.create(engine_profile_json(), time.time())


def test_run_job_done(store, settings):
    job_id = new_job(store)
    worker.run_job(job_id, settings)
    row = store.get(job_id)
    assert row.status == "done" and row.progress == 1.0
    result = PlanResult.model_validate_json(row.result_json)
    assert len(result.days) == 7
    to_http_result(result, load_config().value("eps_fitness_minutes"))


def test_job_for_a_removed_event_fails_with_its_name(store, settings, caplog):
    job_id = store.create(engine_profile_json(goal_event_id="gone"), time.time())
    with caplog.at_level(logging.ERROR, logger="api.worker"):
        worker.run_job(job_id, settings)
    row = store.get(job_id)
    assert row.status == "failed" and row.error == "unknown event 'gone'"
    assert not caplog.records


def test_progress_is_reported_per_day(store, settings, monkeypatch):
    seen = []
    orig = JobStore.set_progress

    def rec(self, job_id, p):
        seen.append(p)
        orig(self, job_id, p)

    monkeypatch.setattr(JobStore, "set_progress", rec)
    worker.run_job(new_job(store), settings)
    # ε plans report over 2 * D layers: the cheapest run's D, then the fittest run's (this goal is missed)
    assert seen == pytest.approx([i / 14 for i in range(1, 15)])


def test_plan_with_deadline_passes_its_deadline_to_make_plan(monkeypatch):
    seen = {}
    def fake(*args, **kwargs):
        seen.update(kwargs)
        raise RuntimeError("stop")
    monkeypatch.setattr(worker, "make_plan", fake)
    before = time.monotonic()
    with pytest.raises(RuntimeError):
        worker.plan_with_deadline(Profile.model_validate_json(engine_profile_json()), fixture_db_path(),
                                  load_config(), load_catalogue(), eps_scale=8.0, timeout_s=30.0)
    assert seen["deadline"] == pytest.approx(before + 30.0, abs=1.0)


def test_a_deadline_passing_during_the_second_run_returns_todays_plan(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(worker.time, "monotonic", lambda: clock[0])
    import optimiser.search.two_runs as two_runs
    monkeypatch.setattr(two_runs.time, "monotonic", lambda: clock[0])
    seen = []
    def on_progress(p):
        seen.append(p)
        if p > 0.5:                                 # the second run's first report: time runs out in the write
            clock[0] = 2000.0
    r = worker.plan_with_deadline(Profile.model_validate_json(engine_profile_json()), fixture_db_path(),
                                  load_config(), load_catalogue(), eps_scale=8.0, timeout_s=60.0,
                                  on_progress=on_progress)
    assert (r.search_meta.runs, r.search_meta.second_run_cut, r.search_meta.kept) == (2, True, "cheapest")


def test_timeout(store, settings):
    job_id = new_job(store)
    worker.run_job(job_id, replace(settings, job_timeout_s=0))
    row = store.get(job_id)
    assert row.status == "failed" and row.error == "timed out after 0 s"


def test_no_feasible_schedule(store, settings, monkeypatch):
    def boom(*a, **k):
        raise NoFeasibleSchedule("merged away")

    monkeypatch.setattr(worker, "make_plan", boom)
    job_id = new_job(store)
    worker.run_job(job_id, settings)
    assert store.get(job_id).error == "no feasible schedule: merged away"


def test_unexpected_error_hides_details(store, settings, monkeypatch, caplog):
    def boom(*a, **k):
        raise RuntimeError("secret internals")

    monkeypatch.setattr(worker, "make_plan", boom)
    job_id = new_job(store)
    with caplog.at_level(logging.ERROR, logger="api.worker"):
        worker.run_job(job_id, settings)
    row = store.get(job_id)
    assert row.status == "failed" and row.error == "internal error while planning"
    assert "secret internals" in caplog.text


class StoreWontOpen:
    def __init__(self, *a, **k):
        raise sqlite3.OperationalError("unable to open database file")


class StoreWontRead(JobStore):
    def get(self, job_id):
        raise sqlite3.OperationalError("database is locked")


def run_through_callback(store, job_id, settings) -> None:
    """Run the job in-process and hand its outcome to the server's done-callback, as the
    pool would."""
    future: Future = Future()
    try:
        worker.run_job(job_id, settings)
    except Exception as exc:
        future.set_exception(exc)
    else:
        future.set_result(None)
    job_done_callback(store, job_id)(future)


@pytest.mark.parametrize("broken_store", [StoreWontOpen, StoreWontRead])
def test_failure_before_start_fails_the_job(store, settings, monkeypatch, broken_store):
    job_id = new_job(store)
    monkeypatch.setattr(worker, "JobStore", broken_store)
    run_through_callback(store, job_id, settings)
    row = store.get(job_id)
    assert row.status == "failed"
    assert row.error == "internal error while planning"


def test_failure_after_start_never_raises(store, settings, monkeypatch, caplog):
    def broken_finish(self, *a, **k):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(JobStore, "finish_done", broken_finish)
    job_id = new_job(store)
    with caplog.at_level(logging.ERROR, logger="api.worker"):
        worker.run_job(job_id, settings)  # does not raise
    assert "disk I/O error" in caplog.text
    # Left running for the read-side timeout; the callback must not overwrite it.
    run_through_callback(store, job_id, settings)
    assert store.get(job_id).status == "running"


def test_skips_a_job_that_is_not_queued(store, settings, monkeypatch):
    calls = []
    monkeypatch.setattr(worker, "make_plan", lambda *a, **k: calls.append(1))
    job_id = new_job(store)
    store.finish_failed(job_id, "server restarted", time.time())
    worker.run_job(job_id, settings)
    assert calls == []
    assert store.get(job_id).error == "server restarted"


def _cut_plans(monkeypatch):
    """The real planner, but every plan says its second search was cut by the deadline."""
    real = worker.make_plan

    def cut(*a, **k):
        r = real(*a, **k)
        return r.model_copy(update={"search_meta": r.search_meta.model_copy(update={"second_run_cut": True})})

    monkeypatch.setattr(worker, "make_plan", cut)


def test_a_cut_plan_is_done_but_not_reusable(store, settings, monkeypatch):
    job_id = new_job(store)
    assert worker.run_job(job_id, settings) is True and store.get(job_id).status == "done"
    _cut_plans(monkeypatch)
    job_id = new_job(store)
    assert worker.run_job(job_id, settings) is False
    assert store.get(job_id).status == "done"
