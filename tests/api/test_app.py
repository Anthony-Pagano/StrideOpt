from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.schemas import HealthOut, ProfileRequest
from api.settings import Settings, SettingsError


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert HealthOut.model_validate(r.json()).status == "ok"


def test_cors_allows_vite_origin(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    r = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_origins_from_env():
    s = Settings.from_env({"STRIDEOPT_CORS_ORIGINS": "http://a.test, http://b.test"})
    assert s.cors_origins == ("http://a.test", "http://b.test")


def test_settings_defaults():
    s = Settings.from_env({})
    assert s == Settings(
        events_db=Path("data/events.sqlite3"),
        jobs_db=Path("data/jobs.sqlite3"),
        max_workers=2,
        job_timeout_s=600.0,
        eps_scale=4.0,
        cors_origins=("http://localhost:5173",),
    )


@pytest.mark.parametrize(
    "name,value",
    [
        ("STRIDEOPT_MAX_WORKERS", "0"),
        ("STRIDEOPT_JOB_TIMEOUT_S", "abc"),
        ("STRIDEOPT_EPS_SCALE", "-1"),
    ],
)
def test_settings_rejects_bad_values(name, value):
    with pytest.raises(SettingsError, match=name):
        Settings.from_env({name: value})


def test_422_detail_is_one_string(api_settings):
    app = create_app(api_settings)

    @app.post("/api/_echo")
    def echo(req: ProfileRequest) -> dict:
        return {}

    with TestClient(app) as c:
        r = c.post("/api/_echo", json={})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert isinstance(detail, str)
    assert "goal_event_id" in detail
    assert "body" not in detail
