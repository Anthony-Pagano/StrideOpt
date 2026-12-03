import logging
import shutil

import pytest
from api_fixtures import profile_body
from fastapi.testclient import TestClient

import api.main
from api.main import create_app
from api.schemas import EventOut, StrataOut
from optimiser.events.db import DistributionNotFound
from optimiser.events.types import AGE_GROUPS


GENERIC = [("10k", "10 km"), ("half_marathon", "Half marathon"),
           ("ironman_70_3", "70.3 triathlon"), ("marathon", "Marathon")]
SPECIFIC = ["synthetic-10k", "synthetic-half-marathon", "synthetic-703", "synthetic-marathon"]


def test_events_lists_generic_races(client):
    r = client.get("/api/events")
    assert r.status_code == 200
    events = [EventOut.model_validate(e) for e in r.json()]
    assert [(e.id, e.name, e.generic) for e in events] == [(i, n, True) for i, n in GENERIC]
    assert all(e.field_synthetic and e.field_races == 1 and "synthetic" in e.field_source
               for e in events)
    assert all(e.field_years for e in events)
    by_id = {e.id: e for e in events}
    assert by_id["ironman_70_3"].event_type == "ironman_70_3"
    assert by_id["ironman_70_3"].sports == ["swim", "bike", "run"]
    assert by_id["marathon"].sports == ["run"]


def test_events_all_includes_specific_races(client):
    events = [EventOut.model_validate(e) for e in client.get("/api/events?all=true").json()]
    assert [e.id for e in events] == [i for i, _ in GENERIC] + sorted(SPECIFIC, key=lambda i: next(
        e.name for e in events if e.id == i))
    assert [e.generic for e in events] == [True] * 4 + [False] * 4
    s703 = next(e for e in events if e.id == "synthetic-703")
    assert s703.event_type == "ironman_70_3"
    assert s703.sports == ["swim", "bike", "run"]
    assert s703.location == "Nowhere"
    assert s703.field_synthetic and "synthetic" in s703.field_source
    assert client.get("/api/events?all=false").json() == client.get("/api/events").json()


def _copy_db_without(tmp_path, api_settings, *, generic: bool, pooled: bool = True):
    from dataclasses import replace
    from sqlalchemy import delete
    from sqlalchemy.orm import Session
    from optimiser.events.db import Event, EventDistribution, open_db

    path = tmp_path / "events.sqlite3"
    shutil.copy(api_settings.events_db, path)
    engine = open_db(path)
    with Session(engine) as session:
        if not generic:
            session.execute(delete(Event).where(Event.id == Event.event_type))
        if not pooled:
            session.execute(delete(EventDistribution).where(
                EventDistribution.event_id.is_(None), EventDistribution.event_type == "marathon"))
        session.commit()
    engine.dispose()
    return replace(api_settings, events_db=path)


def test_old_database_without_generic_rows_lists_its_events(api_settings, tmp_path):
    settings = _copy_db_without(tmp_path, api_settings, generic=False)
    with TestClient(create_app(settings)) as c:
        events = [EventOut.model_validate(e) for e in c.get("/api/events").json()]
    assert sorted(e.id for e in events) == sorted(SPECIFIC)
    assert not any(e.generic for e in events)


def test_event_without_a_field_is_still_listed(api_settings, tmp_path):
    settings = _copy_db_without(tmp_path, api_settings, generic=True, pooled=False)
    with TestClient(create_app(settings)) as c:
        r = c.get("/api/events?all=true")
    assert r.status_code == 200
    events = {e["id"]: EventOut.model_validate(e) for e in r.json()}
    for eid in ("marathon", "synthetic-marathon"):
        e = events[eid]
        assert (e.field_source, e.field_synthetic, e.field_races, e.field_years) == ("", False, 0, "")
    assert events["10k"].field_synthetic


@pytest.mark.parametrize("value", ["maybe", "1", "True", ""])
def test_unknown_all_value_is_a_422(client, value):
    r = client.get("/api/events", params={"all": value})
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], str)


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


def test_events_db_connections_stay_in_one_thread(api_settings, caplog):
    # Regression: a shared engine disposed at shutdown closed connections that threadpool
    # threads had opened, and SQLAlchemy logged sqlite3.ProgrammingError for each.
    with caplog.at_level(logging.ERROR, logger="sqlalchemy"):
        with TestClient(create_app(api_settings)) as c:
            assert c.get("/api/events").status_code == 200
            assert c.get("/api/events/synthetic-703/strata").status_code == 200
            # An unknown event is looked up in the events DB, then refused: no job is run.
            r = c.post("/api/plans", json=profile_body(goal_event_id="nope"))
            assert r.status_code == 422
    assert not [
        rec for rec in caplog.records
        if "SQLite objects created in a thread" in rec.getMessage()
        or (rec.exc_text and "SQLite objects created in a thread" in rec.exc_text)
    ]
    assert not [rec for rec in caplog.records if rec.name.startswith("sqlalchemy")]
