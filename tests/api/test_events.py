import pytest
from fastapi.testclient import TestClient

import api.main
from api.main import create_app
from api.schemas import EventOut, StrataOut
from optimiser.events.db import DistributionNotFound
from optimiser.events.types import AGE_GROUPS


def test_events_lists_fixture_events(client):
    r = client.get("/api/events")
    assert r.status_code == 200
    events = [EventOut.model_validate(e) for e in r.json()]
    assert [e.id for e in events] == ["synthetic-703", "synthetic-marathon"]
    assert events[0].event_type == "ironman_70_3"
    assert events[0].sports == ["swim", "bike", "run"]
    assert events[0].location == "Nowhere"
    assert events[1].sports == ["run"]


def test_strata_for_fixture_event(client):
    r = client.get("/api/events/synthetic-703/strata")
    assert r.status_code == 200
    strata = StrataOut.model_validate(r.json())
    assert strata.genders == ["male", "female"]
    assert strata.age_groups == list(AGE_GROUPS)


def test_strata_leaves_out_unusable_strata(client, monkeypatch):
    real = api.main.get_event_distributions

    def fake(session, event_id, stratum, **kw):
        if stratum.gender == "F":
            raise DistributionNotFound("no data")
        return real(session, event_id, stratum, **kw)

    monkeypatch.setattr(api.main, "get_event_distributions", fake)
    strata = StrataOut.model_validate(client.get("/api/events/synthetic-703/strata").json())
    assert strata.genders == ["male"]
    assert strata.age_groups == list(AGE_GROUPS)


def test_strata_unknown_event_is_404(client):
    r = client.get("/api/events/nope/strata")
    assert r.status_code == 404
    assert isinstance(r.json()["detail"], str)
    assert "nope" in r.json()["detail"]


def test_startup_refuses_missing_events_db(api_settings, tmp_path):
    from dataclasses import replace

    settings = replace(api_settings, events_db=tmp_path / "nope.sqlite3")
    with pytest.raises(RuntimeError, match="build-fixture"):
        with TestClient(create_app(settings)):
            pass
