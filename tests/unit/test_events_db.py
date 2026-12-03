import pytest
from sqlalchemy.orm import Session
from data_fixtures import linear_quantiles
from optimiser.config.loader import load_config
from optimiser.events.db import (DistributionNotFound, Event, EventNotFound, FieldInfo, NotAnEventsDatabase,
                                 delete_event_type_distributions, field_info, get_event_distributions, is_generic,
                                 list_events, open_db, sync_generic_events, upsert_event, write_distribution)
from optimiser.events.fixture import build_fixture_db
from optimiser.events.types import Stratum

M3034 = Stratum("M", "30-34")
TRI = ("swim", "t1", "bike", "t2", "run", "total")

def seed(session, event_id, n, event_type="marathon", segments=("total",), stratum=M3034, lo=9000, hi=19000):
    for seg in segments:
        write_distribution(session, event_id=event_id, event_type=event_type, segment=seg, stratum=stratum,
                           quantiles=linear_quantiles(lo, hi), n=n, n_non_finishers=3, source="test", years="2024")

@pytest.fixture
def session():
    with Session(open_db(":memory:")) as s:
        upsert_event(s, id="m1", name="City Marathon", event_type="marathon")
        upsert_event(s, id="t1", name="Lake 70.3", event_type="ironman_70_3")
        yield s

def test_new_database_has_tables_and_no_events():
    with Session(open_db(":memory:")) as s:
        assert list_events(s) == []

def test_upsert_event_updates_in_place(session):
    upsert_event(session, id="m1", name="Renamed Marathon", event_type="marathon", location="Here")
    assert [(e.id, e.name) for e in list_events(session)] == [("t1", "Lake 70.3"), ("m1", "Renamed Marathon")]

def test_upsert_event_rejects_unknown_type(session):
    with pytest.raises(ValueError, match="ultra"):
        upsert_event(session, id="u1", name="Ultra", event_type="ultra")

def test_specific_race_used_when_n_reaches_min_n(session):
    seed(session, "m1", n=200)
    seed(session, None, n=5000, lo=10000, hi=20000)
    d = get_event_distributions(session, "m1", M3034, min_n=200, min_n_pooled=2)
    assert (d.pooled, d.n, d.source, d.years) == (False, 200, "test", "2024")
    assert set(d.segments) == {"total"} and d.segments["total"].median == 14000
    assert d.event_type.name == "marathon" and d.stratum == M3034

def test_pooled_used_when_specific_n_is_below_min_n(session):
    seed(session, "m1", n=199)
    seed(session, None, n=5000, lo=10000, hi=20000)
    d = get_event_distributions(session, "m1", M3034, min_n=200, min_n_pooled=2)
    assert (d.pooled, d.n) == (True, 5000) and d.segments["total"].median == 15000

def test_pooled_used_when_the_race_has_no_row_for_the_stratum(session):
    seed(session, None, n=5000)
    assert get_event_distributions(session, "m1", M3034, min_n=200, min_n_pooled=2).pooled is True

def test_pooled_curve_below_the_floor_is_refused(session):
    seed(session, None, n=29)
    with pytest.raises(DistributionNotFound, match="too few finishers"):
        get_event_distributions(session, "m1", M3034, min_n=200, min_n_pooled=30)

def test_pooled_curve_at_the_floor_is_served(session):
    seed(session, None, n=30)
    assert get_event_distributions(session, "m1", M3034, min_n=200, min_n_pooled=30).pooled is True

def test_pooled_rows_of_another_event_type_or_stratum_are_never_returned(session):
    seed(session, None, n=5000, event_type="ironman_70_3", segments=TRI)       # other type
    seed(session, None, n=5000, stratum=Stratum("F", "30-34"))                  # other stratum
    with pytest.raises(DistributionNotFound):
        get_event_distributions(session, "m1", M3034, min_n=200, min_n_pooled=2)

def test_no_distribution_names_event_and_stratum(session):
    seed(session, "m1", n=500, stratum=Stratum("F", "30-34"))
    with pytest.raises(DistributionNotFound) as err:
        get_event_distributions(session, "m1", M3034, min_n=200, min_n_pooled=2)
    assert "m1" in str(err.value) and "30-34" in str(err.value)

def test_unknown_event(session):
    with pytest.raises(EventNotFound, match="nope"):
        get_event_distributions(session, "nope", M3034, min_n=200, min_n_pooled=2)

def test_triathlon_returns_every_segment(session):
    seed(session, "t1", n=300, event_type="ironman_70_3", segments=TRI)
    assert set(get_event_distributions(session, "t1", M3034, min_n=200, min_n_pooled=2).segments) == set(TRI)

def test_missing_segment_is_an_error_naming_it(session):
    seed(session, "t1", n=300, event_type="ironman_70_3", segments=("swim", "t1", "bike", "t2", "total"))
    with pytest.raises(DistributionNotFound, match="run"):
        get_event_distributions(session, "t1", M3034, min_n=200, min_n_pooled=2)

def test_file_database_persists(tmp_path):
    path = tmp_path / "events.sqlite"
    with Session(open_db(path)) as s:
        upsert_event(s, id="m1", name="City Marathon", event_type="marathon")
        s.commit()
    with Session(open_db(path)) as s:
        assert [e.id for e in list_events(s)] == ["m1"]

def test_read_path_refuses_an_empty_file_and_leaves_it_untouched(tmp_path):
    path = tmp_path / "empty.sqlite"
    path.write_bytes(b"")
    with pytest.raises(NotAnEventsDatabase):
        open_db(path, create=False)
    assert path.stat().st_size == 0

def test_read_path_refuses_a_missing_file_without_creating_it(tmp_path):
    path = tmp_path / "none.sqlite"
    with pytest.raises(NotAnEventsDatabase):
        open_db(path, create=False)
    assert not path.exists()

def test_read_path_opens_a_fixture_built_database(tmp_path):
    path = tmp_path / "events.sqlite"
    build_fixture_db(path, load_config())
    engine = open_db(path, create=False)
    with Session(engine) as s:
        assert [e.id for e in list_events(s)] == ["10k", "half_marathon", "marathon", "ironman_70_3",   # generic first, by distance
                                                  "synthetic-10k", "synthetic-703", "synthetic-half-marathon",
                                                  "synthetic-marathon"]
    engine.dispose()

def test_read_path_accepts_a_path_starting_with_two_slashes(tmp_path):
    path = tmp_path / "events.sqlite"
    with Session(open_db(path)) as s:
        upsert_event(s, id="m1", name="City Marathon", event_type="marathon")
        s.commit()
    with Session(open_db("/" + str(path), create=False)) as s:        # str(path) is absolute, so this starts with //
        assert [e.id for e in list_events(s)] == ["m1"]

def test_read_path_opens_the_file_it_names_through_a_symlinked_parent(tmp_path, monkeypatch):
    real, other = tmp_path / "real", tmp_path / "other"
    (real / "sub").mkdir(parents=True)
    other.mkdir()
    for folder, event in ((real, "in-real"), (other, "in-other")):
        with Session(open_db(folder / "events.sqlite")) as s:
            upsert_event(s, id=event, name=event, event_type="marathon")
            s.commit()
    (other / "link").symlink_to(real / "sub")                 # other/link/.. is really `real`
    with Session(open_db(other / "link" / ".." / "events.sqlite", create=False)) as s:
        assert [e.id for e in list_events(s)] == ["in-real"]
    monkeypatch.chdir(real)
    with Session(open_db("events.sqlite", create=False)) as s:   # a relative path still works
        assert [e.id for e in list_events(s)] == ["in-real"]


GENERIC_NOTES = "Generic race: compared against every result of this distance in the database."

def event_rows(session):
    return [(e.id, e.name, e.event_type, e.location, e.course_notes) for e in list_events(session)]

@pytest.mark.parametrize("event_type", ["marathon", "10k"])
def test_upsert_event_refuses_a_reserved_id(session, event_type):
    with pytest.raises(ValueError, match="'marathon' is reserved for the generic race"):
        upsert_event(session, id="marathon", name="City Marathon", event_type=event_type)
    assert session.get(Event, "marathon") is None

def test_only_a_generic_upsert_may_use_a_reserved_id(session):
    with pytest.raises(ValueError, match="'m9'"):
        upsert_event(session, id="m9", name="Marathon", event_type="marathon", generic=True)
    upsert_event(session, id="marathon", name="Marathon", event_type="marathon", generic=True)
    assert is_generic(session.get(Event, "marathon")) and not is_generic(session.get(Event, "m1"))

def test_sync_creates_a_generic_race_only_for_a_type_with_a_pooled_total_curve(session):
    seed(session, None, n=5000)                                                          # pooled marathon
    seed(session, "t1", n=300, event_type="ironman_70_3", segments=TRI)                  # a race's own curve only
    assert sync_generic_events(session) == ["marathon"]
    assert event_rows(session) == [("marathon", "Marathon", "marathon", "", GENERIC_NOTES),
                                   ("m1", "City Marathon", "marathon", "", ""),
                                   ("t1", "Lake 70.3", "ironman_70_3", "", "")]

def test_sync_is_idempotent_and_removes_a_generic_race_with_no_curve(session):
    seed(session, None, n=5000)
    seed(session, None, n=5000, event_type="ironman_70_3", segments=TRI)
    assert sync_generic_events(session) == ["ironman_70_3", "marathon"]
    first = event_rows(session)
    assert sync_generic_events(session) == ["ironman_70_3", "marathon"]
    assert event_rows(session) == first and len(first) == 4
    delete_event_type_distributions(session, "marathon")
    assert sync_generic_events(session) == ["ironman_70_3"]
    assert session.get(Event, "marathon") is None
    assert [e.id for e in list_events(session)] == ["ironman_70_3", "m1", "t1"]

@pytest.mark.parametrize("event_type, own_results, needle", [
    ("marathon", False, "event '10k' is of type marathon, but the id '10k' is reserved"),
    ("10k", True, "event '10k' has results of its own, but the id '10k' is reserved"),
])
def test_sync_refuses_a_reserved_id_holding_another_race(session, event_type, own_results, needle):
    session.add(Event(id="10k", name="Old Race", event_type=event_type))    # as an older database may hold
    session.flush()
    if own_results:
        seed(session, "10k", n=300, event_type="10k")
    seed(session, None, n=5000, event_type="10k")
    seed(session, None, n=5000)
    before = event_rows(session)
    with pytest.raises(ValueError, match=needle):
        sync_generic_events(session)
    assert event_rows(session) == before

def test_generic_race_with_too_few_results_reports_not_enough(session):
    seed(session, None, n=29)                                                            # M 30-34: below the floor
    seed(session, None, n=5000, stratum=Stratum("F", "30-34"))
    sync_generic_events(session)
    with pytest.raises(DistributionNotFound) as small:
        get_event_distributions(session, "marathon", M3034, min_n=200, min_n_pooled=30)
    assert str(small.value) == ("too few finishers in the pooled curve for event 'marathon', stratum M 30-34: "
                                "n=29 < 30")
    with pytest.raises(DistributionNotFound) as none:
        get_event_distributions(session, "marathon", Stratum("M", "40-44"), min_n=200, min_n_pooled=30)
    assert str(none.value) == "no 'total' distribution for event 'marathon', stratum M 40-44"
    assert get_event_distributions(session, "marathon", Stratum("F", "30-34"), min_n=200, min_n_pooled=30).n == 5000

def test_field_info_counts_the_races_and_years_of_the_type(session):
    upsert_event(session, id="m2", name="Town Marathon", event_type="marathon")
    for event_id, years in (("m1", "2022,2024"), ("m2", "2023"), (None, "2022,2023,2024")):
        write_distribution(session, event_id=event_id, event_type="marathon", segment="total", stratum=M3034,
                           quantiles=linear_quantiles(9000, 19000), n=300, n_non_finishers=0, source="Real Source",
                           years=years)
    seed(session, "t1", n=300, event_type="ironman_70_3", segments=TRI)                  # another type is not counted
    sync_generic_events(session)
    expected = FieldInfo(source="Real Source", synthetic=False, races=2, years="2022,2023,2024")
    assert field_info(session, "marathon") == expected
    assert field_info(session, "m2") == expected                                       # a race reports its type's field

def test_field_info_errors_match_the_distribution_lookup(session):
    with pytest.raises(EventNotFound, match="nope"):
        field_info(session, "nope")
    with pytest.raises(DistributionNotFound, match="m1"):
        field_info(session, "m1")                                                       # no pooled curve for marathon

def test_field_info_shows_a_non_numeric_years_value_as_stored(session):
    for stratum, years in ((M3034, "2023,2021"), (Stratum("F", "30-34"), "2020s"), (Stratum("M", "40-44"), "2022")):
        write_distribution(session, event_id=None, event_type="marathon", segment="total", stratum=stratum,
                           quantiles=linear_quantiles(9000, 19000), n=300, n_non_finishers=0, source="Real Source",
                           years=years)
    assert field_info(session, "m1").years == "2021,2022,2023,2020s"
