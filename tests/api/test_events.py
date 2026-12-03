import logging
import shutil

import pytest
from api_fixtures import profile_body
from fastapi.testclient import TestClient

import api.main
from api.main import create_app
from api.schemas import EventOut, StrataOut
from optimiser.events.db import DistributionNotFound, EventNotFound
from optimiser.events.types import AGE_GROUPS


GENERIC = [("10k", "10 km"), ("half_marathon", "Half marathon"),           # by total race distance
           ("marathon", "Marathon"), ("ironman_70_3", "70.3 triathlon")]
REAL_SOURCE = "Example results archive (CC BY 4.0)"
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


def _copy_db_without(tmp_path, api_settings, *, generic: bool, pooled: bool = True,
                     real_marathon: bool = False):
    from dataclasses import replace
    from sqlalchemy import delete, update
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
        if real_marathon:  # as the M7 ingest leaves a type: real curves only
            session.execute(update(EventDistribution).where(
                EventDistribution.event_type == "marathon").values(source=REAL_SOURCE))
        session.commit()
    engine.dispose()
    return replace(api_settings, events_db=path)


def test_old_database_without_generic_rows_lists_its_events(api_settings, tmp_path):
    settings = _copy_db_without(tmp_path, api_settings, generic=False)
    with TestClient(create_app(settings)) as c:
        events = [EventOut.model_validate(e) for e in c.get("/api/events").json()]
    assert sorted(e.id for e in events) == sorted(SPECIFIC)
    assert not any(e.generic for e in events)


def test_startup_warns_once_when_the_database_has_no_generic_race(api_settings, tmp_path, caplog):
    settings = _copy_db_without(tmp_path, api_settings, generic=False)
    with caplog.at_level(logging.WARNING, logger="api.main"):
        with TestClient(create_app(settings)) as c:
            assert c.get("/api/events").status_code == 200
    warnings = [rec for rec in caplog.records if rec.name == "api.main"]
    assert [rec.levelno for rec in warnings] == [logging.WARNING]
    assert warnings[0].getMessage() == (
        f"events database {settings.events_db} has no generic race (it was built before generic "
        f"races existed); rebuild it with: uv run optimiser events build-fixture --db {settings.events_db}")


def _startup_warnings(settings, caplog) -> list[logging.LogRecord]:
    with caplog.at_level(logging.WARNING, logger="api.main"):
        with TestClient(create_app(settings)) as c:
            assert c.get("/api/events").status_code == 200
    return [rec for rec in caplog.records if rec.name == "api.main"]


def test_startup_on_a_real_database_without_generic_races_points_to_the_ingest(api_settings, tmp_path,
                                                                               caplog):
    settings = _copy_db_without(tmp_path, api_settings, generic=False, real_marathon=True)
    warnings = _startup_warnings(settings, caplog)
    assert [rec.levelno for rec in warnings] == [logging.WARNING]
    message = warnings[0].getMessage()
    assert message.startswith(f"events database {settings.events_db} has no generic race (it was built "
                              "before generic races existed); re-run the ingest that built it")
    assert "python -m optimiser.events.ingest" in message
    assert "would replace its real results with synthetic ones" in message
    assert "uv run optimiser events build-fixture" not in message
    assert "rebuild it with" not in message


def test_startup_on_a_database_without_curves_suggests_the_fixture(api_settings, tmp_path, caplog):
    from dataclasses import replace
    from optimiser.events.db import open_db

    path = tmp_path / "empty.sqlite3"
    open_db(path).dispose()                                             # the tables, no events, no curves
    settings = replace(api_settings, events_db=path)
    warnings = _startup_warnings(settings, caplog)
    assert [rec.getMessage() for rec in warnings] == [
        f"events database {path} has no generic race (it was built before generic races existed); "
        f"rebuild it with: uv run optimiser events build-fixture --db {path}"]


def test_startup_does_not_warn_on_a_database_with_generic_races(api_settings, caplog):
    with caplog.at_level(logging.WARNING, logger="api.main"):
        with TestClient(create_app(api_settings)):
            pass
    assert not [rec for rec in caplog.records if rec.name == "api.main"]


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


def test_one_event_whose_field_fails_is_listed_without_one(client, monkeypatch, caplog):
    real = api.main.field_info

    def fake(session, event_id):
        if event_id == "synthetic-10k":
            raise EventNotFound(event_id)            # e.g. removed between the list and the lookup
        if event_id == "marathon":
            raise ValueError("unreadable field")
        return real(session, event_id)

    monkeypatch.setattr(api.main, "field_info", fake)
    with caplog.at_level(logging.WARNING, logger="api.main"):
        r = client.get("/api/events?all=true")
    assert r.status_code == 200
    events = {e["id"]: EventOut.model_validate(e) for e in r.json()}
    for eid in ("synthetic-10k", "marathon"):
        e = events[eid]
        assert (e.field_source, e.field_synthetic, e.field_races, e.field_years) == ("", False, 0, "")
    assert events["10k"].field_synthetic and events["synthetic-marathon"].field_synthetic
    logged = [rec for rec in caplog.records if rec.name == "api.main"]
    assert [(rec.getMessage(), rec.levelno) for rec in logged] == [
        ("event marathon: could not describe its field", logging.ERROR)]
    assert logged[0].exc_info is not None and logged[0].exc_info[0] is ValueError


def test_the_all_parameter_keeps_its_public_name(client):
    params = client.get("/openapi.json").json()["paths"]["/api/events"]["get"]["parameters"]
    assert [p["name"] for p in params] == ["all"]
    assert len(client.get("/api/events", params={"all": "true"}).json()) == 8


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
