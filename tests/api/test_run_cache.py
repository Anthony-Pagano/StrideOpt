"""The in-memory cache of POST /api/plans/run."""

import shutil
import sqlite3
import threading
import time
from dataclasses import replace

import pytest
from api_fixtures import engine_profile_json, profile_body
from fastapi.testclient import TestClient

import api.worker as worker
from api.main import create_app
from api.run_cache import RunCache
from api.settings import Settings, SettingsError
from optimiser.search.problem import NoFeasibleSchedule

HEADER = "x-strideopt-cache"


@pytest.fixture
def planned(monkeypatch) -> list[int]:
    """The real planner, counting its calls."""
    calls: list[int] = []
    real = worker.make_plan

    def spy(*a, **k):
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(worker, "make_plan", spy)
    return calls


def run(c, **changes):
    return c.post("/api/plans/run", json=profile_body(**changes))


def test_a_repeat_is_a_hit_with_the_identical_body_and_no_planning(client, planned):
    first = run(client)
    second = run(client)
    assert first.status_code == second.status_code == 200
    assert first.headers[HEADER] == "miss"
    assert second.headers[HEADER] == "hit"
    assert second.content == first.content  # runtime_s included
    assert len(planned) == 1


def test_equivalent_spellings_share_a_key(client, planned):
    run(client)
    body = profile_body(goal_time_seconds=25200.0)
    body["benchmarks"]["bike"].pop("twenty_min_power_watts")  # omitted instead of null
    body = dict(reversed(list(body.items())))  # another key order
    r = client.post("/api/plans/run", json=body)
    assert r.headers[HEADER] == "hit"
    assert len(planned) == 1


@pytest.mark.parametrize(
    "changes",
    [{"goal_time_seconds": 25201}, {"weekly_hours_ceiling": 9}, {"age_group": "35-39"}],
)
def test_a_different_profile_misses(client, planned, changes):
    run(client)
    assert run(client, **changes).headers[HEADER] == "miss"
    assert len(planned) == 2


def test_a_different_eps_scale_misses(api_settings, planned):
    keys = []
    for scale in (api_settings.eps_scale, api_settings.eps_scale + 1):
        with TestClient(create_app(replace(api_settings, eps_scale=scale))) as c:
            assert run(c).headers[HEADER] == "miss"
            keys.append(list(c.app.state.run_cache._entries))
    assert keys[0] != keys[1] and len(planned) == 2


def test_a_changed_config_value_misses(client, planned):
    run(client)
    state = client.app.state
    state.config = state.config.with_values({"beginner_z": state.config.value("beginner_z") - 0.5})
    assert run(client).headers[HEADER] == "miss"
    assert len(planned) == 2


def test_a_changed_catalogue_misses(client, planned):
    run(client)
    state = client.app.state
    workouts = list(state.catalogue.workouts)
    workouts[0] = workouts[0].model_copy(update={"name": workouts[0].name + " changed"})
    state.catalogue = state.catalogue.model_copy(update={"workouts": tuple(workouts)})
    assert run(client).headers[HEADER] == "miss"
    assert len(planned) == 2


def test_a_different_events_database_misses(api_settings, tmp_path, planned):
    """The database file is replaced at the same path (never the shared fixture itself)."""
    path = tmp_path / "events.sqlite3"
    shutil.copy(api_settings.events_db, path)
    edited = tmp_path / "edited.sqlite3"
    shutil.copy(path, edited)
    with sqlite3.connect(edited) as db:
        db.execute("UPDATE event_distribution SET source = source || ' (edited)'")
    with TestClient(create_app(replace(api_settings, events_db=path))) as c:
        run(c)
        assert run(c).headers[HEADER] == "hit"
        shutil.copy(edited, path)
        assert run(c).headers[HEADER] == "miss"
    assert len(planned) == 2


def test_an_internal_error_is_not_cached(client, monkeypatch, planned):
    def boom(*a, **k):
        raise RuntimeError("boom")

    real = worker.make_plan
    monkeypatch.setattr(worker, "make_plan", boom)
    assert run(client).status_code == 500
    assert len(client.app.state.run_cache) == 0
    monkeypatch.setattr(worker, "make_plan", real)
    r = run(client)
    assert r.status_code == 200 and r.headers[HEADER] == "miss"


def test_a_refusal_is_cached_and_repeated_without_planning(client, monkeypatch):
    # no feasible schedule is decided by the inputs alone, so a repeat gets the same 422 at once
    calls = []

    def refuse(*a, **k):
        calls.append(1)
        raise NoFeasibleSchedule("the weekly minimum of 900 min for the week of 2027-01-04")

    monkeypatch.setattr(worker, "make_plan", refuse)
    first, second = run(client), run(client)
    assert (first.status_code, first.headers[HEADER]) == (422, "miss")
    assert (second.status_code, second.headers[HEADER]) == (422, "hit")
    assert first.json() == second.json() == {
        "detail": "no feasible schedule: the weekly minimum of 900 min for the week of 2027-01-04"}
    assert len(calls) == 1


def test_a_timeout_and_a_validation_error_are_not_cached(api_settings):
    with TestClient(create_app(replace(api_settings, run_timeout_s=0))) as c:
        assert run(c).status_code == 504
        assert run(c, goal_event_id="nope").status_code == 422
        assert len(c.app.state.run_cache) == 0


def test_a_cap_violation_is_refused_even_when_the_plan_is_cached(api_settings, planned):
    capped = replace(api_settings, max_weekly_hours=10)
    with TestClient(create_app(capped)) as c:
        assert run(c, weekly_hours_ceiling=10).status_code == 200
        assert run(c, weekly_hours_ceiling=11).status_code == 422


def test_caps_are_checked_before_the_cache_lookup(api_settings, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the cache was looked up before the caps")

    monkeypatch.setattr(RunCache, "get", boom)
    with TestClient(create_app(replace(api_settings, max_weekly_hours=10))) as c:
        r = run(c, weekly_hours_ceiling=11)
    assert r.status_code == 422
    assert "weekly hours above 10" in r.json()["detail"]


def test_a_hit_does_not_wait_for_the_planning_lock(client, planned):
    first = run(client)
    lock: threading.Lock = client.app.state.run_lock
    assert lock.acquire(blocking=False)
    try:
        started = time.monotonic()
        r = run(client)
        waited = time.monotonic() - started
    finally:
        lock.release()
    assert r.headers[HEADER] == "hit" and r.content == first.content
    assert waited < client.app.state.settings.run_queue_s / 10
    assert len(planned) == 1


def test_the_header_is_exposed_to_the_browser(client):
    r = client.post(
        "/api/plans/run", json=profile_body(), headers={"Origin": "http://localhost:5173"}
    )
    assert HEADER in r.headers["access-control-expose-headers"].lower()


def test_size_0_disables_the_cache(api_settings, planned):
    with TestClient(create_app(replace(api_settings, run_cache_size=0))) as c:
        assert run(c).headers[HEADER] == "miss"
        assert run(c).headers[HEADER] == "miss"
    assert len(planned) == 2


def test_the_size_setting():
    assert Settings.from_env({}).run_cache_size == 64
    assert Settings.from_env({"STRIDEOPT_RUN_CACHE_SIZE": "0"}).run_cache_size == 0
    for bad in ("-1", "x", "1.5"):
        with pytest.raises(SettingsError, match="STRIDEOPT_RUN_CACHE_SIZE"):
            Settings.from_env({"STRIDEOPT_RUN_CACHE_SIZE": bad})


def test_a_repeated_job_reuses_the_first_jobs_plan(client):
    # job mode: an identical request ends at once in the finished plan, without a worker
    from api_fixtures import wait_for

    first = client.post("/api/plans", json=profile_body())
    assert (first.status_code, first.headers[HEADER]) == (202, "miss")
    done = wait_for(client, first.json()["job_id"])
    assert done["status"] == "done"
    wait_until_cached = time.monotonic() + 10                    # the done-callback runs just after the job ends
    while len(client.app.state.job_cache) == 0 and time.monotonic() < wait_until_cached:
        time.sleep(0.05)
    second = client.post("/api/plans", json=profile_body())
    assert (second.status_code, second.headers[HEADER]) == (202, "hit")
    again = client.get(f"/api/plans/{second.json()['job_id']}").json()
    assert second.json()["job_id"] != first.json()["job_id"]
    assert (again["status"], again["progress"], again["result"]) == ("done", 1.0, done["result"])


def test_a_repeated_job_reuses_a_refusal(client, monkeypatch):
    # a job that ended with no feasible schedule is stored as "failed"; an identical request's job fails at once
    from api.run_cache import StoredRun

    text = "no feasible schedule: the weekly minimum of 900 min for the week of 2027-01-04"
    monkeypatch.setattr(client.app.state.job_cache, "get", lambda key: StoredRun("failed", text))
    r = client.post("/api/plans", json=profile_body())
    assert (r.status_code, r.headers[HEADER]) == (202, "hit")
    body = client.get(f"/api/plans/{r.json()['job_id']}").json()
    assert (body["status"], body["error"], body["result"]) == ("failed", text, None)


@pytest.mark.parametrize("outcome, remembered", [(True, 1), (False, 0)])
def test_only_a_job_its_inputs_decide_is_remembered(tmp_path, outcome, remembered):
    # run_job returns False for a timeout, an internal error, a missing race or other inputs: nothing is stored
    from concurrent.futures import Future

    from api.jobs import JobStore
    from api.main import job_done_callback

    calls = []
    future: Future = Future()
    future.add_done_callback(job_done_callback(JobStore(tmp_path / "j.sqlite3"), "id", on_reusable=lambda: calls.append(1)))
    future.set_result(outcome)
    assert len(calls) == remembered


def test_run_job_reports_an_outcome_only_for_the_keys_inputs(api_settings, monkeypatch):
    from api.jobs import JobStore

    store = JobStore(api_settings.jobs_db)
    monkeypatch.setattr(worker, "make_plan", lambda *a, **k: (_ for _ in ()).throw(NoFeasibleSchedule("x")))
    mine = worker._same_inputs.__globals__["_FINGERPRINTS"]
    config, catalogue = worker._config_and_catalogue()
    inputs = (mine.config(config), mine.catalogue(catalogue), mine.events_db(api_settings.events_db))
    for given, expected in ((inputs, True), (("other", *inputs[1:]), False), (None, True)):
        job_id = store.create(engine_profile_json(), time.time())
        assert worker.run_job(job_id, api_settings, given) is expected
        assert store.get(job_id).status == "failed"


def test_the_least_recently_used_entry_is_evicted():
    cache = RunCache(2)
    cache.put("a", b"1")
    cache.put("b", b"2")
    assert cache.get("a") == b"1"  # a is now more recent than b
    cache.put("c", b"3")
    assert cache.get("b") is None
    assert cache.get("a") == b"1" and cache.get("c") == b"3"
    assert len(cache) == 2


def test_eviction_through_the_endpoint(api_settings, planned):
    with TestClient(create_app(replace(api_settings, run_cache_size=2))) as c:
        for hours in (6, 7, 8):
            run(c, weekly_hours_ceiling=hours)
        assert run(c, weekly_hours_ceiling=8).headers[HEADER] == "hit"
        assert run(c, weekly_hours_ceiling=6).headers[HEADER] == "miss"  # evicted
    assert len(planned) == 4


def test_size_0_cache_object_stores_nothing():
    cache = RunCache(0)
    cache.put("a", b"1")
    assert cache.get("a") is None and len(cache) == 0


def test_concurrent_use_does_not_corrupt_the_cache():
    cache = RunCache(8)
    errors: list[BaseException] = []

    def work(n: int) -> None:
        try:
            for i in range(500):
                key = f"k{(n * 7 + i) % 20}"
                cache.put(key, key.encode())
                got = cache.get(key)
                assert got is None or got == key.encode()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(cache) == 8


def test_a_plan_whose_second_search_was_cut_is_not_cached(client, planned, monkeypatch):
    real = worker.make_plan

    def cut(*a, **k):
        r = real(*a, **k)
        return r.model_copy(update={"search_meta": r.search_meta.model_copy(update={"second_run_cut": True})})

    monkeypatch.setattr(worker, "make_plan", cut)
    first, second = run(client), run(client)
    assert first.status_code == second.status_code == 200
    assert first.headers[HEADER] == second.headers[HEADER] == "miss"
    assert len(planned) == 2
