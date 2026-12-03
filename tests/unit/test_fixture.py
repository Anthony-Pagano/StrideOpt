import copy, pytest
from sqlalchemy.orm import Session
from optimiser.config.loader import load_config
from optimiser.events.db import FieldInfo, field_info, get_event_distributions, is_generic, list_events
from optimiser.events.fixture import SYNTHETIC_SOURCE, build_fixture_db, load_fixture_params, write_synthetic_csv
from optimiser.events.ingest import NORMALISED_COLUMNS
from optimiser.events.types import AGE_GROUPS, GENDERS, Stratum

def test_csv_has_exactly_the_normalised_columns(tmp_path):
    path = tmp_path / "r.csv"
    write_synthetic_csv(path, load_fixture_params())
    lines = path.read_text().splitlines()
    assert lines[0] == ",".join(NORMALISED_COLUMNS)
    assert len(lines) - 1 == 4 * 22 * 315                      # 4 events, 22 strata, 300 finishers + 15 non-finishers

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
    assert (r.rows_read, r.rows_non_finisher, r.rows_invalid, r.rows_out_of_bounds) == (27720, 1320, 0, 0)
    assert (r.strata_skipped_small, r.distributions_written) == (0, 396)   # 9 segments x 22 strata, race and pooled

@pytest.fixture
def fixture_session(fixture_engine):
    with Session(fixture_engine) as s:
        yield s

def test_specific_races_are_labelled_synthetic(fixture_session):
    specific = [e for e in list_events(fixture_session) if not is_generic(e)]
    assert [e.id for e in specific] == ["synthetic-10k", "synthetic-703", "synthetic-half-marathon",
                                        "synthetic-marathon"]
    assert all("not a real race" in e.name for e in specific)

def test_medians_match_the_parameters(fixture_engine):
    with Session(fixture_engine) as s:
        tri_m = get_event_distributions(s, "synthetic-703", Stratum("M", "30-34"), min_n=200, min_n_pooled=30)
        tri_f = get_event_distributions(s, "synthetic-703", Stratum("F", "30-34"), min_n=200, min_n_pooled=30)
        mar = get_event_distributions(s, "synthetic-marathon", Stratum("M", "25-29"), min_n=200, min_n_pooled=30)
        half = get_event_distributions(s, "synthetic-half-marathon", Stratum("M", "25-29"), min_n=200, min_n_pooled=30)
        ten = get_event_distributions(s, "synthetic-10k", Stratum("M", "25-29"), min_n=200, min_n_pooled=30)
    assert tri_m.segments["bike"].median == pytest.approx(10200, abs=5)
    assert tri_f.segments["bike"].median == pytest.approx(11220, abs=5)
    assert tri_m.segments["swim"].median == pytest.approx(2280, abs=3)
    assert mar.segments["total"].median == pytest.approx(14700, abs=5)
    assert half.segments["total"].median == pytest.approx(7200, abs=5)
    assert ten.segments["total"].median == pytest.approx(3300, abs=5)

def test_source_n_and_the_pooled_fallback(fixture_engine):
    with Session(fixture_engine) as s:
        own = get_event_distributions(s, "synthetic-703", Stratum("M", "30-34"), min_n=200, min_n_pooled=30)
        pooled = get_event_distributions(s, "synthetic-703", Stratum("M", "30-34"), min_n=301, min_n_pooled=30)
    assert (own.source, own.n, own.pooled, own.years) == (SYNTHETIC_SOURCE, 300, False, "2025")
    assert (pooled.pooled, pooled.n) == (True, 300)

def test_every_stratum_resolves_for_every_event(fixture_engine):
    with Session(fixture_engine) as s:
        for event in [e.id for e in list_events(s)]:
            for g in GENDERS:
                for a in AGE_GROUPS:
                    assert get_event_distributions(s, event, Stratum(g, a), min_n=200, min_n_pooled=30).n == 300

def test_times_are_right_skewed(fixture_engine):
    with Session(fixture_engine) as s:
        q = get_event_distributions(s, "synthetic-703", Stratum("M", "30-34"), min_n=200, min_n_pooled=30).segments["bike"].quantiles
    assert q[89] - q[49] > q[49] - q[9]


# Captured from the fixture before the generic races and the two new synthetic races were added.
TRI_M3034_TOTAL = (
    14999.88, 15636.36, 16086.86, 16454.36, 16780.75, 17086.94, 17332.62, 17520.96, 17583.28,
    17697.8, 17774.26, 17862.44, 17950.68, 18030.16, 18115.5, 18192.56, 18266.64, 18360.84,
    18459.46, 18544.4, 18656.82, 18746.38, 18848.56, 18895.8, 18943.25, 19004.44, 19089.33,
    19154.12, 19194.43, 19309.6, 19405.28, 19489.56, 19583.01, 19644.260000000002, 19713.45,
    19768.16, 19829.3, 19888.46, 19914.05, 19944.8, 19994.21, 20053.96, 20112.85, 20170.12,
    20204.15, 20262.32, 20323.27, 20392.32, 20473.0, 20561.0, 20652.39, 20722.4, 20800.41, 20898.46,
    20985.15, 21049.16, 21120.899999999998, 21175.72, 21213.99, 21274.8, 21315.17, 21349.76,
    21410.85, 21469.72, 21555.4, 21604.84, 21699.88, 21764.36, 21847.39, 21961.2, 22047.45, 22135.4,
    22226.78, 22294.4, 22358.25, 22457.36, 22509.02, 22655.86, 22754.29, 22887.800000000003,
    22996.31, 23133.48, 23231.48, 23340.12, 23423.25, 23521.379999999997, 23697.86, 23823.24,
    23987.420000000002, 24066.4, 24245.33, 24347.559999999998, 24556.61, 24925.18, 25208.25,
    25668.839999999993, 26224.479999999996, 26949.139999999996, 28051.669999999995,
)
MARATHON_F4044_TOTAL = (
    10821.44, 11343.04, 11700.73, 11982.48, 12218.25, 12424.039999999999, 12607.87, 12775.6,
    12930.41, 13074.3, 13210.16, 13338.96, 13460.8, 13578.54, 13691.3, 13799.4, 13905.050000000001,
    14006.88, 14106.73, 14203.6, 14298.28, 14391.18, 14482.1, 14571.039999999999, 14658.75,
    14745.460000000001, 14831.17, 14915.16, 14998.88, 15080.9, 15162.63, 15243.36, 15324.09,
    15403.82, 15483.55, 15562.28, 15640.38, 15719.12, 15796.86, 15874.6, 15952.34, 16030.08,
    16107.82, 16185.56, 16263.300000000001, 16341.039999999999, 16419.78, 16497.52, 16576.26,
    16655.0, 16734.23, 16813.96, 16894.22, 16974.88, 17056.15, 17138.32, 17221.04, 17303.76,
    17388.48, 17473.6, 17559.31, 17647.02, 17735.1, 17824.8, 17915.85, 18007.54, 18101.56, 18197.24,
    18294.23, 18393.2, 18494.86, 18597.8, 18703.72, 18811.62, 18922.5, 19037.36, 19154.2, 19275.24,
    19400.82, 19529.8, 19663.74, 19803.64, 19949.5, 20101.32, 20261.25, 20429.12, 20607.06,
    20795.920000000002, 20998.81, 21216.7, 21453.47, 21713.359999999997, 22001.28, 22327.14,
    22703.0, 23150.839999999993, 23707.659999999993, 24455.459999999995, 25632.219999999994,
)

def test_existing_synthetic_races_are_unchanged(fixture_session):
    tri = get_event_distributions(fixture_session, "synthetic-703", Stratum("M", "30-34"), min_n=200, min_n_pooled=30)
    mar = get_event_distributions(fixture_session, "synthetic-marathon", Stratum("F", "40-44"), min_n=200,
                                  min_n_pooled=30)
    assert (tri.pooled, tri.n, mar.pooled, mar.n) == (False, 300, False, 300)
    assert tri.segments["total"].quantiles == TRI_M3034_TOTAL
    assert mar.segments["total"].quantiles == MARATHON_F4044_TOTAL

def test_fixture_has_a_generic_race_per_distance(fixture_session):
    generic = list_events(fixture_session, generic_only=True)
    assert [(e.id, e.name) for e in generic] == [("10k", "10 km"), ("half_marathon", "Half marathon"),  # by distance
                                                 ("marathon", "Marathon"), ("ironman_70_3", "70.3 triathlon")]
    assert all(is_generic(e) for e in generic)
    assert {e.id for e in list_events(fixture_session)} >= {"synthetic-703", "synthetic-marathon",
                                                             "synthetic-half-marathon", "synthetic-10k"}

def test_a_generic_race_uses_the_pooled_curve(fixture_session):
    s = Stratum("M", "30-34")
    generic = get_event_distributions(fixture_session, "ironman_70_3", s, min_n=200, min_n_pooled=30)
    specific = get_event_distributions(fixture_session, "synthetic-703", s, min_n=10**9, min_n_pooled=30)  # forced to pooled
    assert generic.pooled and generic.segments["total"].quantiles == specific.segments["total"].quantiles
    assert dict(generic.segments) == dict(specific.segments) and generic.n == specific.n

def test_field_info_for_the_fixture(fixture_session):
    info = field_info(fixture_session, "half_marathon")
    assert info == FieldInfo(source=SYNTHETIC_SOURCE, synthetic=True, races=1, years="2025")
