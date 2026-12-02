from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings
from physio_fixtures import fixture_db_path


@pytest.fixture
def api_settings(tmp_path: Path) -> Settings:
    return Settings(
        events_db=Path(fixture_db_path()),
        jobs_db=tmp_path / "jobs.sqlite3",
        max_workers=1,
        job_timeout_s=60.0,
        eps_scale=8.0,
        cors_origins=("http://localhost:5173",),
    )


@pytest.fixture
def client(api_settings: Settings):
    with TestClient(create_app(api_settings)) as c:
        yield c
