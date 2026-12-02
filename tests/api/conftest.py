import warnings
from pathlib import Path

import pytest

# starlette's TestClient prefers httpx2; httpx is the pinned dev dependency. The warning fires
# at import time (during collection), so a pytest_configure filter would be too late.
with warnings.catch_warnings():
    warnings.filterwarnings(
        "ignore", message="Using `httpx` with `starlette.testclient` is deprecated"
    )
    from fastapi.testclient import TestClient

from api.main import create_app  # noqa: E402
from api.settings import Settings  # noqa: E402
from physio_fixtures import fixture_db_path  # noqa: E402


def engine_profile_json(days: int = 7, **changes) -> str:
    """The engine-style 70.3 example profile with a block of `days` days, as JSON."""
    import json
    from datetime import date, timedelta

    path = Path(__file__).resolve().parents[2] / "cli" / "examples" / "profile_703.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    start = date.fromisoformat(data["block_start_date"])
    data["race_date"] = (start + timedelta(days=days)).isoformat()
    data.update(changes)
    return json.dumps(data)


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
