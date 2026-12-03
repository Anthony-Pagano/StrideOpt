import dataclasses
import logging
import tracemalloc

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from optimiser.events import ingest
from optimiser.events.db import EventDistribution, open_db, upsert_event
from optimiser.events.ingest import (
    INGEST_REASONS, NORMALISED_COLUMNS, IngestDetail, IngestReport, ingest_results,
)

HEADER = ",".join(NORMALISED_COLUMNS)
BOUNDS = {"marathon": {"total": [7200, 43200]},
          "ironman_70_3": {"swim": [600, 7200], "t1": [30, 3600], "bike": [5400, 28800],
                           "t2": [30, 3600], "run": [3600, 28800], "total": [10800, 61200]}}


def marathon(event, total, gender="M", age="30-34", year=2024, status="finisher"):
    return f"{event},{year},{gender},{age},,,,,,{total},{status}"


def tri(event, swim=2000, t1=200, bike=10000, t2=100, run=7000, off=0, gender="M",
        status="finisher"):
    total = swim + t1 + bike + t2 + run + off
    return f"{event},2024,{gender},30-34,{swim},{t1},{bike},{t2},{run},{total},{status}"


def write(tmp_path, lines, name="results.csv", header=HEADER):
    path = tmp_path / name
    path.write_text("\n".join([header, *lines]) + "\n")
    return path


@pytest.fixture
def session():
    with Session(open_db(":memory:")) as s:
        upsert_event(s, id="m1", name="Marathon One", event_type="marathon")
        upsert_event(s, id="m2", name="Marathon Two", event_type="marathon")
        upsert_event(s, id="t1", name="Lake 70.3", event_type="ironman_70_3")
        yield s


def good_tri(n=4):
    return [tri("t1", swim=2000 + 10 * i) for i in range(n)]


def run(session, path, **kw):
    return ingest_results(session, [path], source="test", bounds=BOUNDS, **kw)


def total_row(session):
    return session.scalars(select(EventDistribution).where(
        EventDistribution.event_id == "t1", EventDistribution.segment == "total")).one()


def test_without_a_tolerance_a_mismatched_row_is_kept(session, tmp_path):
    report = run(session, write(tmp_path, good_tri(3) + [tri("t1", off=500)]))
    assert (total_row(session).n, report.rows_sum_mismatch) == (4, 0)


def test_mismatch_beyond_the_tolerance_is_dropped_and_counted(session, tmp_path):
    report = run(session, write(tmp_path, good_tri(3) + [tri("t1", off=6)]), sum_tolerance_s=5)
    assert (total_row(session).n, report.rows_sum_mismatch) == (3, 1)


def test_mismatch_equal_to_the_tolerance_is_kept(session, tmp_path):
    report = run(session, write(tmp_path, good_tri(3) + [tri("t1", off=5)]), sum_tolerance_s=5)
    assert (total_row(session).n, report.rows_sum_mismatch) == (4, 0)


def test_single_sport_types_are_not_sum_checked(session, tmp_path):
    lines = [marathon("m1", 10000 + 100 * i) for i in range(5)]
    detail = IngestDetail()
    report = run(session, write(tmp_path, lines), sum_tolerance_s=5, detail=detail)
    assert report.rows_sum_mismatch == 0
    assert detail.per_race["m1"]["kept"] == 5


def test_bounds_are_checked_before_the_sum(session, tmp_path):
    lines = good_tri(3) + [tri("t1", bike=100, off=900)]
    report = run(session, write(tmp_path, lines), sum_tolerance_s=5)
    assert (report.rows_out_of_bounds, report.rows_sum_mismatch) == (1, 0)


def test_detail_counts_per_race(session, tmp_path):
    blank_swim = "t1,2024,M,30-34,,200,10000,100,7000,19300,finisher"
    lines = (good_tri(3) + [tri("t1", status="dnf"), blank_swim, tri("t1", bike=100),
                            tri("t1", off=500), tri("t1", gender="X")])
    detail = IngestDetail()
    report = run(session, write(tmp_path, lines), sum_tolerance_s=5, detail=detail)
    assert dict(detail.per_race["t1"]) == {
        "read": 8, "kept": 3, "non_finisher": 1, "missing_segment": 1,
        "out_of_bounds": 1, "sum_mismatch": 1, "invalid": 1}
    assert (report.rows_read, report.rows_invalid) == (8, 2)


def test_detail_counts_per_stratum(session, tmp_path):
    lines = good_tri(3) + [tri("t1", gender="X"), tri("t1", off=500)]
    detail = IngestDetail()
    run(session, write(tmp_path, lines), sum_tolerance_s=5, detail=detail)
    assert detail.per_stratum[("t1", "M", "30-34")]["kept"] == 3
    assert detail.per_stratum[("t1", "M", "30-34")]["sum_mismatch"] == 1
    assert all(k[1] in ("M", "F") for k in detail.per_stratum)
    assert detail.per_race["t1"]["invalid"] == 1


def test_detail_starts_empty():
    d = IngestDetail()
    assert (d.per_race, d.per_stratum) == ({}, {})
    assert INGEST_REASONS[0] == "read"


def test_one_log_line_per_race_with_counts(session, tmp_path, caplog):
    lines = good_tri(3) + [marathon("m1", 10000 + 100 * i) for i in range(5)]
    with caplog.at_level(logging.INFO, logger="optimiser.events.ingest"):
        run(session, write(tmp_path, lines), detail=IngestDetail())
    records = [r for r in caplog.records if r.name == "optimiser.events.ingest"]
    assert len(records) == 2
    assert "m1" in records[0].getMessage() and "t1" in records[1].getMessage()
    assert all("kept=" in r.getMessage() for r in records)


def test_report_fields_are_backward_compatible():
    assert [f.name for f in dataclasses.fields(IngestReport)][:6] == [
        "rows_read", "rows_non_finisher", "rows_invalid", "rows_out_of_bounds",
        "strata_skipped_small", "distributions_written"]
    assert [f.name for f in dataclasses.fields(IngestReport)][6:] == [
        "rows_sum_mismatch", "synthetic_races_removed", "generic_races_removed"]


def test_quantiles_are_non_decreasing_for_every_written_row(session, tmp_path):
    lines = good_tri(6) + [marathon("m1", 9000 + 137 * i) for i in range(9)]
    run(session, write(tmp_path, lines), sum_tolerance_s=5)
    rows = session.scalars(select(EventDistribution)).all()
    assert rows
    for r in rows:
        assert list(r.quantiles) == sorted(r.quantiles)


def test_a_refused_call_is_refused_before_any_write(session, tmp_path):
    lines = good_tri(3) + [marathon("nope", 10000)]
    with pytest.raises(ValueError, match="line 5"):
        run(session, write(tmp_path, lines))
    assert session.scalars(select(EventDistribution)).all() == []


def test_a_large_file_is_ingested_within_a_memory_budget(session, tmp_path):
    path = tmp_path / "big.csv"
    with open(path, "w") as fh:
        fh.write(HEADER + "\n")
        for i in range(200_000):
            fh.write(marathon("m1", 10000 + i % 20000) + "\n")
    tracemalloc.start()
    try:
        report = run(session, path)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert report.rows_read == 200_000
    assert peak < 50 * 1024 * 1024


def curves(session):
    return [(r.event_id, r.segment, r.gender, r.age_group, r.n, r.quantiles)
            for r in session.scalars(select(EventDistribution).order_by(EventDistribution.id))]


def test_a_one_shot_iterator_of_paths_is_read_in_both_passes(session, tmp_path):
    path = write(tmp_path, good_tri(4) + [marathon("m1", 10000 + 100 * i) for i in range(3)])
    expected = ingest_results(session, [path], source="test", bounds=BOUNDS)
    before = curves(session)
    report = ingest_results(session, (p for p in [path]), source="test", bounds=BOUNDS)
    assert report == expected and report.rows_read == 7
    assert [c[1:] for c in curves(session)] == [c[1:] for c in before] and before


@pytest.mark.parametrize("extra_id", ["m2", "Test Athlete 1"])
def test_a_file_that_changes_between_passes_is_refused_before_any_write(
        session, tmp_path, monkeypatch, extra_id):
    path = write(tmp_path, good_tri(4))
    run(session, path)
    before = curves(session)
    real = ingest._data_rows
    calls = []

    def changing(p):
        calls.append(p)
        yield from real(p)
        if len(calls) == 2:  # the second pass sees one more row than the first
            yield 99, [extra_id, "2024", "M", "30-34", "", "", "", "", "", "10000", "finisher"]

    monkeypatch.setattr(ingest, "_data_rows", changing)
    with pytest.raises(ValueError) as exc:
        run(session, path)
    assert str(exc.value) == "results.csv line 99: the file changed during ingest"
    assert curves(session) == before
