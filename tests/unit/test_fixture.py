import copy, pytest
from sqlalchemy.orm import Session
from optimiser.config.loader import load_config
from optimiser.events.db import get_event_distributions, list_events
from optimiser.events.fixture import SYNTHETIC_SOURCE, build_fixture_db, load_fixture_params, write_synthetic_csv
from optimiser.events.ingest import NORMALISED_COLUMNS
from optimiser.events.types import AGE_GROUPS, GENDERS, Stratum

def test_csv_has_exactly_the_normalised_columns(tmp_path):
    path = tmp_path / "r.csv"
    write_synthetic_csv(path, load_fixture_params())
    lines = path.read_text().splitlines()
    assert lines[0] == ",".join(NORMALISED_COLUMNS)
    assert len(lines) - 1 == 2 * 22 * 315                      # 2 events, 22 strata, 300 finishers + 15 non-finishers

def test_generation_is_deterministic(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    write_synthetic_csv(a, load_fixture_params())
    write_synthetic_csv(b, load_fixture_params())
    assert a.read_bytes() == b.read_bytes()

def test_rank_multiplier_must_be_coprime_with_n(tmp_path):
    params = copy.deepcopy(load_fixture_params())
    params["events"][0]["segments"]["swim"]["rank_multiplier"] = 6
    with pytest.raises(ValueError, match="rank_multiplier"):
        write_synthetic_csv(tmp_path / "r.csv", params)

def test_build_reports_what_it_ingested(tmp_path):
    r = build_fixture_db(tmp_path / "events.sqlite", load_config())
    assert (r.rows_read, r.rows_non_finisher, r.rows_invalid, r.rows_out_of_bounds) == (13860, 660, 0, 0)
    assert (r.strata_skipped_small, r.distributions_written) == (0, 308)

def test_events_are_labelled_synthetic(fixture_engine):
    with Session(fixture_engine) as s:
        assert [e.id for e in list_events(s)] == ["synthetic-703", "synthetic-marathon"]
        assert all("not a real race" in e.name for e in list_events(s))

def test_medians_match_the_parameters(fixture_engine):
    with Session(fixture_engine) as s:
        tri_m = get_event_distributions(s, "synthetic-703", Stratum("M", "30-34"), min_n=200, min_n_pooled=30)
        tri_f = get_event_distributions(s, "synthetic-703", Stratum("F", "30-34"), min_n=200, min_n_pooled=30)
        mar = get_event_distributions(s, "synthetic-marathon", Stratum("M", "25-29"), min_n=200, min_n_pooled=30)
    assert tri_m.segments["bike"].median == pytest.approx(10200, abs=5)
    assert tri_f.segments["bike"].median == pytest.approx(11220, abs=5)
    assert tri_m.segments["swim"].median == pytest.approx(2280, abs=3)
    assert mar.segments["total"].median == pytest.approx(14700, abs=5)

def test_source_n_and_the_pooled_fallback(fixture_engine):
    with Session(fixture_engine) as s:
        own = get_event_distributions(s, "synthetic-703", Stratum("M", "30-34"), min_n=200, min_n_pooled=30)
        pooled = get_event_distributions(s, "synthetic-703", Stratum("M", "30-34"), min_n=301, min_n_pooled=30)
    assert (own.source, own.n, own.pooled, own.years) == (SYNTHETIC_SOURCE, 300, False, "2025")
    assert (pooled.pooled, pooled.n) == (True, 300)

def test_every_stratum_resolves_for_both_events(fixture_engine):
    with Session(fixture_engine) as s:
        for event in ("synthetic-703", "synthetic-marathon"):
            for g in GENDERS:
                for a in AGE_GROUPS:
                    assert get_event_distributions(s, event, Stratum(g, a), min_n=200, min_n_pooled=30).n == 300

def test_times_are_right_skewed(fixture_engine):
    with Session(fixture_engine) as s:
        q = get_event_distributions(s, "synthetic-703", Stratum("M", "30-34"), min_n=200, min_n_pooled=30).segments["bike"].quantiles
    assert q[89] - q[49] > q[49] - q[9]
