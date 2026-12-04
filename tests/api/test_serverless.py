"""Serverless mode: no pool, no job store, an events database built on first use."""

import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
from api_fixtures import profile_body
from fastapi.testclient import TestClient

import api.events_db as events_db
import api.worker as worker
from api.main import create_app
from api.schemas import PlanRunOut
from api.settings import Settings
from optimiser.search.problem import NoFeasibleSchedule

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
    assert app.state.settings.max_block_weeks == 24
    assert app.state.settings.max_weekly_hours == 20.0
    c = TestClient(app)
    assert c.post("/api/plans", json=profile_body()).json() == SYNC_ONLY
    assert c.get("/api/events/ironman_70_3/strata").status_code == 200


# A 25-week block at 21 h: over both of serverless mode's default caps (24 weeks, 20 h).
OVER_WEEKS = {"race_date": "2027-06-28"}  # 2027-01-04 + 25 weeks
AT_WEEKS = {"race_date": "2027-06-21"}  # + 24 weeks


@pytest.fixture
def no_planning(monkeypatch):
    """Planning fails at once with a known text: a 422 carrying it means the caps let it through."""
    def boom(*a, **k):
        raise NoFeasibleSchedule("not planned in this test")

    monkeypatch.setattr(worker, "make_plan", boom)
    return {"detail": "no feasible schedule: not planned in this test"}


@pytest.fixture
def capped(serverless_settings, api_settings) -> Settings:
    defaults = Settings.from_env({"STRIDEOPT_MODE": "serverless"})
    return replace(
        serverless_settings,
        events_db=api_settings.events_db,
        max_block_weeks=defaults.max_block_weeks,
        max_weekly_hours=defaults.max_weekly_hours,
    )


@pytest.mark.parametrize(
    "changes,detail,field",
    [
        (
            OVER_WEEKS,
            "blocks longer than 24 weeks are not available on this deployment",
            "block_weeks",
        ),
        (
            {"weekly_hours_ceiling": 21},
            "weekly hours above 20 are not available on this deployment",
            "weekly_hours",
        ),
        (
            {"weekly_hours_ceiling": 20.5},
            "weekly hours above 20 are not available on this deployment",
            "weekly_hours",
        ),
    ],
)
def test_run_refuses_profiles_beyond_the_caps(capped, no_planning, changes, detail, field):
    """A cap's refusal names the input it refuses, so a client can open the step that sets it."""
    with TestClient(create_app(capped)) as c:
        r = c.post("/api/plans/run", json=profile_body(**changes))
    assert r.status_code == 422
    assert r.json() == {"detail": detail, "field": field}


def test_cap_refusals_are_declared_in_the_openapi_schema(capped):
    with TestClient(create_app(capped)) as c:
        spec = c.get("/openapi.json").json()
    declared = spec["paths"]["/api/plans/run"]["post"]["responses"]["422"]
    ref = declared["content"]["application/json"]["schema"]["$ref"]
    schema = spec["components"]["schemas"][ref.rsplit("/", 1)[-1]]
    assert schema["required"] == ["detail"]
    assert set(schema["properties"]) == {"detail", "field"}


def test_run_accepts_profiles_at_the_caps(capped, no_planning):
    with TestClient(create_app(capped)) as c:
        r = c.post("/api/plans/run", json=profile_body(weekly_hours_ceiling=20, **AT_WEEKS))
    assert r.json() == no_planning


def test_server_mode_has_no_caps(client, no_planning):
    for changes in (OVER_WEEKS, {"weekly_hours_ceiling": 21}):
        r = client.post("/api/plans/run", json=profile_body(**changes))
        assert r.json() == no_planning


def test_profile_rules_come_before_the_caps(capped):
    with TestClient(create_app(capped)) as c:
        r = c.post("/api/plans/run", json=profile_body(race_date="2028-01-04"))
    assert r.status_code == 422
    assert "at most 52 weeks" in r.json()["detail"]
    assert "field" not in r.json()  # only a cap's refusal names a field
