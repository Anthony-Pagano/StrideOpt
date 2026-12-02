import pytest

from optimiser.config.loader import load_config
from optimiser.events.db import open_db
from optimiser.events.fixture import build_fixture_db


@pytest.fixture(scope="session")
def fixture_engine(tmp_path_factory):
    path = tmp_path_factory.mktemp("events") / "events.sqlite"
    build_fixture_db(path, load_config())
    engine = open_db(path)
    yield engine
    engine.dispose()
