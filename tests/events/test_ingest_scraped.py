"""ingest_scraped and the ingest command, driven from hand-built row caches."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from optimiser.config.loader import load_config
from optimiser.events.db import (
    Event, EventDistribution, FieldInfo, field_info, get_event_distributions, list_events,
    open_db, upsert_event, write_distribution,
)
from optimiser.events.fixture import SYNTHETIC_SOURCE, build_fixture_db
from optimiser.events.ingest import IngestDetail, ingest_scraped, main
from optimiser.events.scrapers import SOURCES, get_source
from optimiser.events.scrapers import __main__ as scrapers_main
from optimiser.events.scrapers.base import RaceRef, ResultRow
from optimiser.events.scrapers.cache import RowCacheWriter
from optimiser.events.scrapers.settings import RaceSelection, RealDataSettings
from optimiser.events.types import AGE_GROUPS, Stratum
from personal_cells import CONTACT, IDENTIFIERS

FIXTURES = Path(__file__).parent / "fixtures"
BOUNDS = load_config().value("ingest_segment_bounds_s")
M3034 = Stratum("M", "30-34")
ATTRIBUTION = "Test Source, synthetic, 2024"
SIX = {"swim", "t1", "bike", "t2", "run", "total"}


def tri_row(race_id, year, i=0, status="finisher", **over):
    if status != "finisher":
        return ResultRow(race_id, year, "M", "30-34", None, None, None, None, None, None, status)
    cells = dict(swim_s=2000 + 10 * i, t1_s=200, bike_s=10000, t2_s=100, run_s=7000)
    cells.update(over)
    total = over.get("total_s", sum(cells.values()))
    cells.pop("total_s", None)
    return ResultRow(race_id, year, "M", "30-34", total_s=total, status=status, **cells)


def marathon_row(race_id, year, total):
    return ResultRow(race_id, year, "M", "30-34", None, None, None, None, None, total,
                     "finisher")


def build_cache(root, source_id, races, attribution=ATTRIBUTION, parser_version=None):
    """races: {(race_id, year): [ResultRow, ...]}; every race is typed by its first row."""
    writer = RowCacheWriter(root, source_id)
    for (race_id, year), rows in races.items():
        etype = "marathon" if rows[0].swim_s is None and rows[0].total_s else "ironman_70_3"
        race = RaceRef(race_id, race_id.title(), etype, year, "https://zenodo.org/x")
        for row in rows:
            writer.add(race, row)
    version = SOURCES[source_id].parser_version if parser_version is None else parser_version
    writer.commit({"attribution": attribution, "url": "u", "md5": "m", "counts": {},
                   "parser_version": version})


def sel(id, keys, event_type="ironman_70_3", source="zenodo_ironman", **kw):
    return RaceSelection(id=id, name=f"Race {id}", event_type=event_type, location="Here",
                         source=source, race_keys=tuple(keys), **kw)


def settings(*races):
    return RealDataSettings(fetch_min_interval_s=2.0, sum_tolerance_s=5,
                            report_min_n_quantiles=10, races=tuple(races))


def tri_races():
    return {
        ("alpha", 2018): [tri_row("alpha", 2018, i) for i in range(3)],
        ("alpha", 2019): [tri_row("alpha", 2019, i) for i in range(2)],
        ("beta", 2019): [tri_row("beta", 2019, i) for i in range(5)],
    }


@pytest.fixture
def session():
    with Session(open_db(":memory:")) as s:
        yield s


def run(session, tmp_path, cfg, *, sources=("zenodo_ironman",), types=("ironman_70_3",),
        detail=None):
    return ingest_scraped(session, scraped_dir=tmp_path, sources=sources, event_types=types,
                          settings=cfg, bounds=BOUNDS, detail=detail)


def two_tri_setup(tmp_path):
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    return settings(sel("tri-a", ["alpha"]), sel("tri-b", ["beta"]))


def test_selected_races_become_events_with_distributions(session, tmp_path):
    reports = run(session, tmp_path, two_tri_setup(tmp_path))
    assert [e.id for e in list_events(session)] == ["ironman_70_3", "tri-a", "tri-b"]
    d = get_event_distributions(session, "tri-a", M3034, min_n=1, min_n_pooled=2)
    assert (d.n, d.pooled, d.years) == (5, False, "2018,2019")
    assert set(d.segments) == SIX
    assert reports["ironman_70_3"].rows_read == 10


def test_source_field_carries_the_attribution(session, tmp_path):
    run(session, tmp_path, two_tri_setup(tmp_path))
    d = get_event_distributions(session, "tri-b", M3034, min_n=1, min_n_pooled=2)
    assert d.source == ATTRIBUTION


def test_pooled_curve_combines_the_ingested_races(session, tmp_path):
    run(session, tmp_path, two_tri_setup(tmp_path))
    d = get_event_distributions(session, "tri-a", M3034, min_n=1000, min_n_pooled=2)
    assert (d.pooled, d.n) == (True, 10)


def test_two_race_keys_merge_into_one_event(session, tmp_path):
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    run(session, tmp_path, settings(sel("tri-ab", ["alpha", "beta"])))
    assert [e.id for e in list_events(session)] == ["ironman_70_3", "tri-ab"]
    d = get_event_distributions(session, "tri-ab", M3034, min_n=1, min_n_pooled=2)
    assert d.n == 10


def test_dnf_rows_are_excluded_and_counted(session, tmp_path):
    rows = [tri_row("alpha", 2019, i) for i in range(4)]
    rows += [tri_row("alpha", 2019, status="dnf"), tri_row("alpha", 2019, status="dsq")]
    build_cache(tmp_path, "zenodo_ironman", {("alpha", 2019): rows})
    run(session, tmp_path, settings(sel("tri-a", ["alpha"])))
    total = session.scalars(select(EventDistribution).where(
        EventDistribution.event_id == "tri-a", EventDistribution.segment == "total")).one()
    assert (total.n, total.n_non_finishers) == (4, 2)


def test_out_of_bounds_and_mismatched_rows_are_dropped(session, tmp_path):
    rows = [tri_row("alpha", 2019, i) for i in range(4)]
    rows += [tri_row("alpha", 2019, swim_s=100, total_s=9999),   # swim below its lower bound
             tri_row("alpha", 2019, total_s=19300 + 60)]          # segments do not add up
    build_cache(tmp_path, "zenodo_ironman", {("alpha", 2019): rows})
    reports = run(session, tmp_path, settings(sel("tri-a", ["alpha"])))
    r = reports["ironman_70_3"]
    assert (r.rows_out_of_bounds, r.rows_sum_mismatch) == (1, 1)


def test_unselected_event_type_is_left_alone(session, tmp_path):
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    build_cache(tmp_path, "zenodo_marathons",
                {("city", 2019): [marathon_row("city", 2019, 10000 + 100 * i) for i in range(4)]})
    cfg = settings(sel("tri-a", ["alpha"]),
                   sel("mar-c", ["city"], "marathon", "zenodo_marathons"))
    run(session, tmp_path, cfg, sources=("zenodo_ironman", "zenodo_marathons"),
        types=("ironman_70_3", "marathon"))

    def marathon_curves():
        rows = session.scalars(select(EventDistribution).where(
            EventDistribution.event_type == "marathon").order_by(EventDistribution.id)).all()
        return [(r.event_id, r.segment, r.quantiles, r.n) for r in rows]

    before = marathon_curves()
    assert before
    run(session, tmp_path, cfg, sources=("zenodo_ironman",), types=("ironman_70_3",))
    assert marathon_curves() == before


def test_missing_cache_is_refused_before_any_write(session, tmp_path):
    with pytest.raises(ValueError, match="zenodo_ironman"):
        run(session, tmp_path, settings(sel("tri-a", ["alpha"])))
    assert session.scalars(select(Event)).all() == []


def test_a_cache_from_an_older_parser_is_refused_before_any_write(session, tmp_path):
    build_cache(tmp_path, "zenodo_marathons",
                {("city", 2019): [marathon_row("city", 2019, 10000 + 100 * i) for i in range(4)]},
                parser_version=1)
    cfg = settings(sel("mar-c", ["city"], "marathon", "zenodo_marathons"))
    with pytest.raises(ValueError) as exc:
        run(session, tmp_path, cfg, sources=("zenodo_marathons",), types=("marathon",))
    assert str(exc.value) == (
        "zenodo_marathons: the cache was built by an older parser; fetch the source again")
    assert session.scalars(select(Event)).all() == []


def test_a_race_key_cached_as_another_type_is_refused_before_any_write(session, tmp_path):
    build_cache(tmp_path, "zenodo_ironman",
                {("city", 2019): [marathon_row("city", 2019, 10000 + 100 * i) for i in range(4)],
                 **tri_races()})
    with pytest.raises(ValueError) as exc:
        run(session, tmp_path, settings(sel("tri-a", ["alpha", "city"])))
    assert str(exc.value) == (
        "race 'tri-a': race_key 'city' is cached as marathon, not ironman_70_3")
    assert session.scalars(select(Event)).all() == []


@pytest.mark.parametrize("missing", ["attribution", "races", "counts", "all"])
def test_an_incomplete_manifest_is_refused(session, tmp_path, missing):
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    path = tmp_path / "zenodo_ironman" / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if missing == "all":
        manifest = ["not", "a", "manifest"]
    else:
        del manifest[missing]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        run(session, tmp_path, settings(sel("tri-a", ["alpha"])))
    assert str(exc.value) == (
        "zenodo_ironman: cache manifest is incomplete; fetch the source again")
    assert session.scalars(select(Event)).all() == []


def test_unknown_race_key_is_refused_naming_it(session, tmp_path):
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    with pytest.raises(ValueError, match="no-such-race"):
        run(session, tmp_path, settings(sel("tri-a", ["alpha", "no-such-race"])))
    assert session.scalars(select(Event)).all() == []


def test_no_selected_race_is_refused(session, tmp_path):
    with pytest.raises(ValueError):
        run(session, tmp_path, settings(sel("tri-a", ["alpha"])), types=("marathon",))


def test_other_events_of_the_type_block_the_ingest(session, tmp_path):
    db = tmp_path / "events.db"
    build_fixture_db(db, load_config())
    engine = open_db(db)
    with Session(engine) as s:
        upsert_event(s, id="tri-old", name="Old Tri", event_type="ironman_70_3")    # a real race
        write_distribution(s, event_id="tri-old", event_type="ironman_70_3", segment="total",
                           stratum=M3034, quantiles=[18000.0 + 10 * i for i in range(99)],
                           n=50, n_non_finishers=0, source="Old Source", years="2017")
        build_cache(tmp_path, "zenodo_ironman", tri_races())
        with pytest.raises(ValueError, match="tri-old") as exc:
            run(s, tmp_path, settings(sel("tri-a", ["alpha"])))
        assert "--db" in str(exc.value)
        assert "synthetic-703" not in str(exc.value)          # a synthetic race never blocks
        assert [e.id for e in list_events(s) if e.id == "tri-a"] == []
        assert s.get(Event, "synthetic-703") is not None      # the refused ingest removed nothing
        d = get_event_distributions(s, "synthetic-703", Stratum("M", "30-34"),
                                    min_n=1, min_n_pooled=2)
        assert d.n > 0 and d.source == SYNTHETIC_SOURCE
    engine.dispose()


@pytest.mark.parametrize("sources", [[], [SYNTHETIC_SOURCE, "Old Source"]],
                         ids=["no curves", "mixed sources"])
def test_a_race_is_replaced_only_when_all_its_curves_are_synthetic(session, tmp_path, sources):
    upsert_event(session, id="tri-old", name="Old Tri", event_type="ironman_70_3")
    for i, source in enumerate(sources):
        write_distribution(session, event_id="tri-old", event_type="ironman_70_3",
                           segment="total", stratum=Stratum("M", AGE_GROUPS[i]),
                           quantiles=[18000.0 + 10 * q for q in range(99)], n=50,
                           n_non_finishers=0, source=source, years="2017")
    with pytest.raises(ValueError, match="tri-old"):
        run(session, tmp_path, two_tri_setup(tmp_path))
    assert session.get(Event, "tri-old") is not None


def test_the_ingest_adds_a_generic_race_over_the_pooled_curve(session, tmp_path):
    run(session, tmp_path, two_tri_setup(tmp_path))
    generic = get_event_distributions(session, "ironman_70_3", M3034, min_n=1, min_n_pooled=2)
    pooled = get_event_distributions(session, "tri-a", M3034, min_n=1000, min_n_pooled=2)
    assert (generic.pooled, generic.n, generic.source) == (True, 10, ATTRIBUTION)
    assert dict(generic.segments) == dict(pooled.segments)


def test_a_generic_race_does_not_block_ingesting_its_type_again(session, tmp_path):
    cfg = two_tri_setup(tmp_path)
    run(session, tmp_path, cfg)
    assert session.get(Event, "ironman_70_3") is not None
    run(session, tmp_path, cfg)
    assert [e.id for e in list_events(session)] == ["ironman_70_3", "tri-a", "tri-b"]


def test_a_real_ingest_replaces_the_synthetic_field_for_its_type_only(tmp_path):
    db = tmp_path / "events.db"
    build_fixture_db(db, load_config())
    engine = open_db(db)

    def tri_state(s):
        rows = s.scalars(select(EventDistribution).where(
            EventDistribution.event_type == "ironman_70_3").order_by(EventDistribution.id)).all()
        return [(r.event_id, r.segment, r.gender, r.age_group, r.quantiles, r.n, r.source)
                for r in rows], field_info(s, "ironman_70_3")

    with Session(engine) as s:
        assert field_info(s, "marathon").synthetic is True
        tri_before = tri_state(s)
        build_cache(tmp_path, "zenodo_marathons",
                    {("city", 2019): [marathon_row("city", 2019, 10000 + 100 * i)
                                      for i in range(4)]})
        reports = run(s, tmp_path, settings(sel("mar-c", ["city"], "marathon", "zenodo_marathons")),
                      sources=("zenodo_marathons",), types=("marathon",))
        s.commit()
    assert reports["marathon"].synthetic_races_removed == ("synthetic-marathon",)
    with Session(engine) as s:
        assert s.get(Event, "synthetic-marathon") is None
        assert s.scalars(select(EventDistribution).where(
            EventDistribution.source == SYNTHETIC_SOURCE,
            EventDistribution.event_type == "marathon")).all() == []
        assert field_info(s, "marathon") == FieldInfo(
            source=ATTRIBUTION, synthetic=False, races=1, years="2019")
        assert tri_state(s) == tri_before
        assert field_info(s, "ironman_70_3") == FieldInfo(
            source=SYNTHETIC_SOURCE, synthetic=True, races=1, years="2025")
        d = get_event_distributions(s, "marathon", M3034, min_n=200, min_n_pooled=2)
        assert (d.pooled, d.n, d.source) == (True, 4, ATTRIBUTION)
        assert [e.id for e in list_events(s)] == [
            "10k", "half_marathon", "marathon", "ironman_70_3", "mar-c",
            "synthetic-10k", "synthetic-703", "synthetic-half-marathon"]
    engine.dispose()


def test_main_prints_the_synthetic_races_it_removed(tmp_path, capsys):
    db = tmp_path / "events.db"
    build_fixture_db(db, load_config())
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    code = main(["--sources", "zenodo_ironman", "--event-types", "ironman_70_3",
                 "--db", str(db), "--scraped-dir", str(tmp_path),
                 "--settings", str(settings_yaml(tmp_path, TRI_ONLY))])
    assert code == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["ironman_70_3"]["synthetic_races_removed"] == ["synthetic-703"]
    assert printed["ironman_70_3"]["generic_races_removed"] == []
    engine = open_db(db, create=False)
    with Session(engine) as s:
        assert s.get(Event, "synthetic-703") is None and s.get(Event, "synthetic-marathon")
    engine.dispose()


def test_main_reports_a_generic_race_left_without_a_pooled_curve(tmp_path, capsys):
    db = tmp_path / "events.db"
    build_fixture_db(db, load_config())
    build_cache(tmp_path, "zenodo_marathons",       # one finisher: too few for any curve
                {("city", 2019): [marathon_row("city", 2019, 10000)]})
    cfg = settings_yaml(tmp_path, '{id: mar-c, name: "Mar C", event_type: marathon, '
                                  'source: zenodo_marathons, race_keys: [city]}')
    code = main(["--sources", "zenodo_marathons", "--event-types", "marathon", "--db", str(db),
                 "--scraped-dir", str(tmp_path), "--settings", str(cfg)])
    assert code == 0
    printed = json.loads(capsys.readouterr().out)["marathon"]
    assert (printed["synthetic_races_removed"], printed["generic_races_removed"]) == (
        ["synthetic-marathon"], ["marathon"])
    engine = open_db(db, create=False)
    with Session(engine) as s:
        assert [e.id for e in list_events(s, generic_only=True)] == [
            "10k", "half_marathon", "ironman_70_3"]
    engine.dispose()


def db_state(s):
    events = [(e.id, e.name, e.event_type, e.location, e.course_notes)
              for e in s.scalars(select(Event).order_by(Event.id))]
    rows = [(r.id, r.event_id, r.event_type, r.segment, r.gender, r.age_group, r.quantiles,
             r.n, r.source, r.years)
            for r in s.scalars(select(EventDistribution).order_by(EventDistribution.id))]
    return events, rows


@pytest.mark.parametrize("race_id", ["marathon", "10k"])
def test_a_race_id_reserved_for_a_generic_race_is_refused_before_any_write(tmp_path, race_id):
    db = tmp_path / "events.db"
    build_fixture_db(db, load_config())
    engine = open_db(db)
    with Session(engine) as s:
        build_cache(tmp_path, "zenodo_marathons",
                    {("city", 2019): [marathon_row("city", 2019, 10000 + 100 * i)
                                      for i in range(4)]})
        before = db_state(s)
        with pytest.raises(ValueError) as exc:
            run(s, tmp_path, settings(sel(race_id, ["city"], "marathon", "zenodo_marathons")),
                sources=("zenodo_marathons",), types=("marathon",))
        assert str(exc.value) == (
            f"race {race_id!r}: the id is reserved for the generic race of that distance")
        assert db_state(s) == before                   # read in the same session: no rollback
    engine.dispose()


def test_a_database_with_a_reserved_id_holding_another_race_is_refused(session, tmp_path):
    session.add(Event(id="10k", name="Old Race", event_type="ironman_70_3"))
    session.flush()
    before = db_state(session)
    with pytest.raises(ValueError,
                       match="event '10k' is of type ironman_70_3, but the id '10k' is reserved"):
        run(session, tmp_path, two_tri_setup(tmp_path))
    assert db_state(session) == before


def test_two_calls_sharing_a_detail_log_only_their_own_races(session, tmp_path, caplog):
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    build_cache(tmp_path, "zenodo_marathons",
                {("city", 2019): [marathon_row("city", 2019, 10000 + 100 * i) for i in range(4)]})
    cfg = settings(sel("tri-a", ["alpha"]), sel("mar-c", ["city"], "marathon", "zenodo_marathons"))
    detail = IngestDetail()
    with caplog.at_level(logging.INFO, logger="optimiser.events.ingest"):
        run(session, tmp_path, cfg, sources=("zenodo_ironman", "zenodo_marathons"),
            types=("ironman_70_3", "marathon"), detail=detail)
    lines = [r.getMessage() for r in caplog.records]
    assert sum(m.startswith("tri-a:") for m in lines) == 1
    assert sum(m.startswith("mar-c:") for m in lines) == 1
    assert set(detail.per_race) == {"tri-a", "mar-c"}


def settings_yaml(tmp_path, *race_lines):
    path = tmp_path / "settings.yaml"
    path.write_text(
        'fetch_min_interval_s: {value: 2.0, status: decision, source: "t"}\n'
        'ingest_sum_tolerance_s: {value: 5, status: assumption, source: "t"}\n'
        'report_min_n_quantiles: {value: 10, status: decision, source: "t"}\n'
        "races:\n  value:\n" + "".join(f"    - {line}\n" for line in race_lines)
        + '  status: decision\n  source: "t"\n')
    return path


def test_main_prints_reports_and_exits_0(tmp_path, capsys):
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    cfg = settings_yaml(tmp_path, '{id: tri-a, name: "Tri A", event_type: ironman_70_3, '
                                   'source: zenodo_ironman, race_keys: [alpha]}')
    db = tmp_path / "events.db"
    code = main(["--sources", "zenodo_ironman", "--event-types", "ironman_70_3",
                 "--db", str(db), "--scraped-dir", str(tmp_path), "--settings", str(cfg)])
    assert code == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["ironman_70_3"]["rows_read"] == 5
    engine = open_db(db, create=False)
    with Session(engine) as s:
        assert [e.id for e in list_events(s)] == ["ironman_70_3", "tri-a"]
    engine.dispose()


def test_main_errors_exit_2_with_one_line(tmp_path, capsys):
    cfg = settings_yaml(tmp_path, '{id: tri-a, name: "Tri A", event_type: ironman_70_3, '
                                   'source: zenodo_ironman, race_keys: [alpha]}')
    db = tmp_path / "events.db"
    code = main(["--sources", "zenodo_ironman", "--event-types", "ironman_70_3",
                 "--db", str(db), "--scraped-dir", str(tmp_path), "--settings", str(cfg)])
    assert code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.strip().splitlines()) == 1
    assert "zenodo_ironman" in captured.err


TRI_ONLY = ('{id: tri-a, name: "Tri A", event_type: ironman_70_3, '
            'source: zenodo_ironman, race_keys: [alpha]}')


@pytest.mark.parametrize("args, needle", [
    (["--sources", "zenodo_ironman", "nowhere", "--event-types", "ironman_70_3"], "nowhere"),
    (["--sources", "zenodo_ironman", "--event-types", "ironman_70_3", "curling"], "curling"),
    (["--sources", "zenodo_ironman", "--event-types", "ironman_70_3", "marathon"], "marathon"),
    (["--sources", "zenodo_marathons", "--event-types", "ironman_70_3"], "ironman_70_3"),
])
def test_main_refuses_bad_arguments_before_opening_the_database(tmp_path, capsys, args, needle):
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    cfg = settings_yaml(tmp_path, TRI_ONLY)
    db = tmp_path / "events.db"
    code = main([*args, "--db", str(db), "--scraped-dir", str(tmp_path), "--settings", str(cfg)])
    assert code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.strip().splitlines()) == 1 and needle in captured.err
    assert not db.exists()


def test_main_reports_an_incomplete_manifest_in_one_line(tmp_path, capsys):
    build_cache(tmp_path, "zenodo_ironman", tri_races())
    path = tmp_path / "zenodo_ironman" / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    del manifest["attribution"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    code = main(["--sources", "zenodo_ironman", "--event-types", "ironman_70_3",
                 "--db", str(tmp_path / "events.db"), "--scraped-dir", str(tmp_path),
                 "--settings", str(settings_yaml(tmp_path, TRI_ONLY))])
    assert code == 2
    captured = capsys.readouterr()
    assert captured.err == (
        "error: zenodo_ironman: cache manifest is incomplete; fetch the source again\n")


def test_database_holds_no_identifier(tmp_path):
    scraped = tmp_path / "scraped"
    for source_id, name in (("zenodo_ironman", "zenodo_ironman_sample.csv"),
                            ("zenodo_marathons", "zenodo_marathons_sample.csv")):
        body = (FIXTURES / name).read_bytes()
        url = get_source(source_id, scraped).url

        def handle(request: httpx.Request, url=url, body=body) -> httpx.Response:
            if str(request.url) == url:
                return httpx.Response(200, content=body, headers={"content-type": "text/csv"})
            return httpx.Response(404)

        code = scrapers_main.main(
            ["fetch", "--source", source_id, "--scraped-dir", str(scraped),
             "--contact", CONTACT],
            transport=httpx.MockTransport(handle), sleep=lambda s: None,
            md5=hashlib.md5(body).hexdigest())
        assert code == 0
    cfg = settings_yaml(
        tmp_path,
        '{id: testville, name: "Testville 70.3", event_type: ironman_70_3, '
        'source: zenodo_ironman, race_keys: [ironman-70-3-testville]}',
        '{id: test-city, name: "Test City", event_type: marathon, '
        'source: zenodo_marathons, race_keys: [chicago-marathon]}')
    db = tmp_path / "events.db"
    code = main(["--sources", "zenodo_ironman", "zenodo_marathons",
                 "--event-types", "ironman_70_3", "marathon", "--db", str(db),
                 "--scraped-dir", str(scraped), "--settings", str(cfg)])
    assert code == 0
    data = db.read_bytes()
    assert b"testville" in data
    for ident in [*IDENTIFIERS, CONTACT]:
        assert ident.encode() not in data, ident
