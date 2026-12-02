import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from optimiser.events.db import EventDistribution, get_event_distributions, open_db, upsert_event
from optimiser.events.ingest import NORMALISED_COLUMNS, ingest_results
from optimiser.events.types import Stratum

HEADER = ",".join(NORMALISED_COLUMNS)
BOUNDS = {"marathon": {"total": [7200, 43200]},
          "ironman_70_3": {"swim": [600, 7200], "t1": [30, 3600], "bike": [5400, 28800],
                           "t2": [30, 3600], "run": [3600, 28800], "total": [10800, 61200]}}
M3034 = Stratum("M", "30-34")

def marathon(event, total, gender="M", age="30-34", year=2024, status="finisher"):
    return f"{event},{year},{gender},{age},,,,,,{total},{status}"

def tri(event, swim, t1, bike, t2, run, status="finisher"):
    return f"{event},2024,M,30-34,{swim},{t1},{bike},{t2},{run},{swim + t1 + bike + t2 + run},{status}"

def write(tmp_path, lines, name="results.csv", header=HEADER):
    path = tmp_path / name
    path.write_text("\n".join([header, *lines]) + "\n")
    return path

def run(session, *paths):
    return ingest_results(session, list(paths), source="test", bounds=BOUNDS)

FIVE = [marathon("m1", t) for t in (10000, 10100, 10200, 10300, 10400)]

@pytest.fixture
def session():
    with Session(open_db(":memory:")) as s:
        upsert_event(s, id="m1", name="Marathon One", event_type="marathon")
        upsert_event(s, id="m2", name="Marathon Two", event_type="marathon")
        upsert_event(s, id="t1", name="Lake 70.3", event_type="ironman_70_3")
        yield s

def test_file_with_a_names_column_is_refused(session, tmp_path):
    path = write(tmp_path, [l + ",Jane Doe" for l in FIVE], header=HEADER + ",name")
    with pytest.raises(ValueError, match="name"):
        run(session, path)
    assert session.scalar(select(func.count()).select_from(EventDistribution)) == 0

def test_unknown_event_is_refused(session, tmp_path):
    with pytest.raises(ValueError, match="nope"):
        run(session, write(tmp_path, [marathon("nope", 10000)]))

def test_quantiles_from_five_finishers(session, tmp_path):
    report = run(session, write(tmp_path, FIVE))
    d = get_event_distributions(session, "m1", M3034, min_n=1, min_n_pooled=2)
    q = d.segments["total"].quantiles
    assert (d.n, d.pooled, d.source, d.years) == (5, False, "test", "2024")
    assert (q[0], q[49], q[98]) == pytest.approx((10004, 10200, 10396))
    assert (report.rows_read, report.distributions_written) == (5, 2)        # one race row, one pooled row

def test_non_finishers_are_excluded_and_counted(session, tmp_path):
    lines = FIVE + [marathon("m1", "", status="dnf"), marathon("m1", 9000, status="dsq")]
    report = run(session, write(tmp_path, lines))
    row = session.scalars(select(EventDistribution).where(EventDistribution.event_id == "m1")).one()
    assert (row.n, row.n_non_finishers, report.rows_non_finisher) == (5, 2, 2)
    assert get_event_distributions(session, "m1", M3034, min_n=1, min_n_pooled=2).segments["total"].median == 10200

def test_out_of_bounds_rows_are_dropped(session, tmp_path):
    report = run(session, write(tmp_path, FIVE + [marathon("m1", 100), marathon("m1", 99999)]))
    assert report.rows_out_of_bounds == 2
    assert get_event_distributions(session, "m1", M3034, min_n=1, min_n_pooled=2).n == 5

def test_malformed_rows_are_skipped_and_counted(session, tmp_path):
    bad = [marathon("m1", 10000, gender="X"), marathon("m1", 10000, age="12-17"),
           marathon("m1", "fast"), marathon("m1", ""), marathon("m1", 10000, status="walked")]
    report = run(session, write(tmp_path, FIVE + bad))
    assert (report.rows_read, report.rows_invalid) == (10, 5)
    assert get_event_distributions(session, "m1", M3034, min_n=1, min_n_pooled=2).n == 5

def test_pooled_row_combines_races_of_one_type(session, tmp_path):
    second = [marathon("m2", t, year=2023) for t in (11000, 11100, 11200, 11300, 11400)]
    run(session, write(tmp_path, FIVE, "a.csv"), write(tmp_path, second, "b.csv"))
    d = get_event_distributions(session, "m1", M3034, min_n=1000, min_n_pooled=2)             # forces the pooled row
    assert (d.pooled, d.n, d.years) == (True, 10, "2023,2024")
    assert d.segments["total"].median == pytest.approx(10700)

def test_triathlon_writes_every_segment_and_drops_a_row_with_one_bad_segment(session, tmp_path):
    lines = [tri("t1", 2000, 200, 9000, 150, 6000), tri("t1", 2100, 210, 9100, 160, 6100),
             tri("t1", 2200, 220, 9200, 170, 6200), tri("t1", 2100, 210, 100, 160, 6100)]   # last: bike impossible
    report = run(session, write(tmp_path, lines))
    d = get_event_distributions(session, "t1", M3034, min_n=1, min_n_pooled=2)
    assert set(d.segments) == {"swim", "t1", "bike", "t2", "run", "total"} and d.n == 3
    assert (d.segments["bike"].median, d.segments["total"].median) == (9100, 17670)
    assert (report.rows_out_of_bounds, report.distributions_written) == (1, 12)

def test_single_finisher_stratum_is_not_stored(session, tmp_path):
    report = run(session, write(tmp_path, FIVE + [marathon("m1", 12000, gender="F")]))
    assert report.strata_skipped_small == 2                                    # race group and pooled group
    with pytest.raises(LookupError):
        get_event_distributions(session, "m1", Stratum("F", "30-34"), min_n=1, min_n_pooled=2)

def test_ingesting_again_replaces_rows(session, tmp_path):
    path = write(tmp_path, FIVE)
    run(session, path)
    run(session, path)
    assert session.scalar(select(func.count()).select_from(EventDistribution)) == 2

def test_a_call_rebuilds_the_whole_event_type(session, tmp_path):
    second = [marathon("m2", t) for t in (11000, 11100, 11200, 11300, 11400)]
    run(session, write(tmp_path, FIVE, "a.csv"), write(tmp_path, second, "b.csv"))
    run(session, write(tmp_path, FIVE, "a.csv"))                               # m2 is not in this call
    d = get_event_distributions(session, "m2", M3034, min_n=1, min_n_pooled=2)
    assert (d.pooled, d.n) == (True, 5)                                        # m2's own rows are gone

def test_headerless_file_is_refused_without_echoing_its_contents(session, tmp_path):
    path = tmp_path / "results.csv"
    path.write_text("m1,2024,M,30-34,,,,,,10000,finisher,Jane Doe\n")
    with pytest.raises(ValueError) as err:
        run(session, path)
    assert "Jane" not in str(err.value) and "10000" not in str(err.value)

def test_shifted_row_does_not_echo_a_name_as_an_event_id(session, tmp_path):
    with pytest.raises(ValueError) as err:
        run(session, write(tmp_path, ["Jane Doe,2024,M,30-34,,,,,,10000,finisher"]))
    assert "Jane" not in str(err.value) and "line 2" in str(err.value)

def test_event_id_with_a_trailing_newline_is_not_slug_shaped(session, tmp_path):
    with pytest.raises(ValueError, match="event_id is not a valid id"):
        run(session, write(tmp_path, ['"m9\n",2024,M,30-34,,,,,,10000,finisher']))

def test_a_refused_call_leaves_the_database_untouched(session, tmp_path):
    run(session, write(tmp_path, FIVE, "a.csv"))
    with pytest.raises(ValueError):
        run(session, write(tmp_path, FIVE, "a.csv"), write(tmp_path, [marathon("nope", 10000)], "b.csv"))
    assert get_event_distributions(session, "m1", M3034, min_n=1, min_n_pooled=2).n == 5
