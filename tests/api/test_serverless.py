"""Serverless mode: no pool, no job store, an events database built on first use."""

import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
from api_fixtures import profile_body
from fastapi.testclient import TestClient

import api.events_db as events_db
from api.main import create_app
from api.schemas import PlanRunOut
from api.settings import Settings

SYNC_ONLY = {"detail": "this deployment plans synchronously: use POST /api/plans/run"}


@pytest.fixture
def serverless_settings(api_settings: Settings, tmp_path: Path) -> Settings:
    return replace(
        api_settings,
        mode="serverless",
        events_db=tmp_path / "missing" / "events.sqlite3",
        jobs_db=tmp_path / "never" / "jobs.sqlite3",
    )


@pytest.fixture
def builds(monkeypatch) -> list[Path]:
    """Count fixture builds; each is slowed down so concurrent requests overlap it."""
    calls: list[Path] = []
    real = events_db.build_fixture_db

    def slow_build(path, config):
        calls.append(Path(path))
        time.sleep(0.3)
        return real(path, config)

    monkeypatch.setattr(events_db, "build_fixture_db", slow_build)
    return calls


def test_starts_without_pool_job_store_or_events_db(serverless_settings, builds):
    with TestClient(create_app(serverless_settings)) as c:
        assert c.get("/api/health").json() == {"status": "ok"}
        state = c.app.state
        assert not hasattr(state, "pool") and not hasattr(state, "store")
    assert not serverless_settings.jobs_db.parent.exists()
    assert not serverless_settings.events_db.exists()
    assert builds == []


def test_builds_the_events_db_once_under_concurrent_first_requests(serverless_settings, builds):
    path = serverless_settings.events_db
    with TestClient(create_app(serverless_settings)) as c:
        barrier = threading.Barrier(2)
        responses = []

        def first_request():
            barrier.wait()
            responses.append(c.get("/api/events"))

        threads = [threading.Thread(target=first_request) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        assert [r.status_code for r in responses] == [200, 200]
        assert responses[0].json() == responses[1].json()
        assert {e["id"] for e in responses[0].json()} >= {"ironman_70_3", "marathon"}
        assert len(builds) == 1
        assert builds[0] != path  # built aside, then moved into place
        assert path.exists()
        assert sorted(p.name for p in path.parent.iterdir()) == [path.name]
        assert c.get("/api/events/ironman_70_3/strata").status_code == 200
        assert len(builds) == 1


def test_an_existing_events_db_is_used_as_it_is(serverless_settings, api_settings, builds):
    settings = replace(serverless_settings, events_db=api_settings.events_db)
    with TestClient(create_app(settings)) as c:
        assert c.get("/api/events").status_code == 200
    assert builds == []


def test_works_without_the_lifespan(serverless_settings):
    """Vercel may not run the ASGI lifespan: every serverless route must work without it."""
    c = TestClient(create_app(serverless_settings))  # no `with`: startup never runs
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/events").status_code == 200
    strata = c.get("/api/events/ironman_70_3/strata")
    assert strata.status_code == 200 and strata.json()["genders"]
    assert c.get("/api/events/nope/strata").status_code == 404
    r = c.post("/api/plans/run", json=profile_body(goal_event_id="ironman_70_3"))
    assert r.status_code == 200, r.text
    plan = PlanRunOut.model_validate(r.json())
    assert plan.goal_event_id == "ironman_70_3" and len(plan.result.days) == 7
    csv = c.post("/api/exports/plan.csv", json=r.json()["result"])
    assert csv.status_code == 200 and csv.text.startswith("date,sport,")
    ics = c.post("/api/exports/plan.ics", json=r.json()["result"])
    assert ics.status_code == 200 and ics.text.startswith("BEGIN:VCALENDAR\r\n")


@pytest.mark.parametrize(
    "method,path",
    [
        ("post", "/api/plans"),
        ("get", "/api/plans/abc"),
        ("get", "/api/plans/abc/export.csv"),
        ("get", "/api/plans/abc/export.ics"),
    ],
)
def test_job_endpoints_say_this_deployment_plans_synchronously(serverless_settings, method, path):
    with TestClient(create_app(serverless_settings)) as c:
        kwargs = {"json": profile_body()} if method == "post" else {}
        r = getattr(c, method)(path, **kwargs)
    assert r.status_code == 404
    assert r.json() == SYNC_ONLY


def test_job_endpoints_are_not_advertised(serverless_settings):
    with TestClient(create_app(serverless_settings)) as c:
        paths = c.get("/openapi.json").json()["paths"]
    assert "/api/plans/run" in paths and "/api/exports/plan.csv" in paths
    assert "/api/plans" not in paths and "/api/plans/{job_id}" not in paths


def test_vercel_entrypoint_is_a_serverless_app(monkeypatch, tmp_path):
    import importlib

    monkeypatch.setenv("STRIDEOPT_EVENTS_DB", str(tmp_path / "events.sqlite3"))
    monkeypatch.setenv("STRIDEOPT_RUN_TIMEOUT_S", "100")
    monkeypatch.delenv("STRIDEOPT_MODE", raising=False)
    import api.vercel_app as vercel_app

    app = importlib.reload(vercel_app).app
    assert app.state.settings.mode == "serverless"
    assert app.state.settings.run_timeout_s == 100.0
    c = TestClient(app)
    assert c.post("/api/plans", json=profile_body()).json() == SYNC_ONLY
    assert c.get("/api/events/ironman_70_3/strata").status_code == 200
