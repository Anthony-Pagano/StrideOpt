import pytest
from data_fixtures import sample_distributions
from optimiser.config.loader import ConfigError, load_config
from optimiser.events.quantiles import Z_MAX
from optimiser.events.types import event_type
from optimiser.profile.anchors import Anchors
from optimiser.profile.baseline import (anchor_from_split_s, bike_power_from_speed, bike_speed_from_power,
                                        compute_baseline, predicted_split_s)

CFG = load_config()
BIKE_MODEL = CFG.value("bike_speed_model")
TRI, MARATHON = event_type("ironman_70_3"), event_type("marathon")
RUN, CSS = 3.6, 0.87

def test_bike_power_from_speed_closed_form():
    assert bike_power_from_speed(10.0, BIKE_MODEL) == pytest.approx(239.68, abs=0.01)   # (192 + 41.69) / 0.975

def test_bike_speed_inverts_power():
    for v in (5.0, 9.0, 12.5):
        assert bike_speed_from_power(bike_power_from_speed(v, BIKE_MODEL), BIKE_MODEL) == pytest.approx(v, abs=1e-6)
    assert bike_speed_from_power(250, BIKE_MODEL) > bike_speed_from_power(200, BIKE_MODEL)

def test_split_models():
    assert predicted_split_s("run", RUN, TRI, CFG) == pytest.approx(21097.5 / (3.6 * 0.88))
    assert predicted_split_s("run", RUN, MARATHON, CFG) == pytest.approx(42195 / (3.6 * 0.90))
    assert predicted_split_s("swim", CSS, TRI, CFG) == pytest.approx(1900 / (0.87 * 0.95))
    assert predicted_split_s("bike", 250, TRI, CFG) == pytest.approx(90000 / bike_speed_from_power(200, BIKE_MODEL))
    assert 9000 < predicted_split_s("bike", 250, TRI, CFG) < 10200          # about 2 h 41 min

@pytest.mark.parametrize("sport, anchor", [("bike", 250.0), ("run", RUN), ("swim", CSS)])
def test_anchor_from_split_inverts_the_model(sport, anchor):
    split = predicted_split_s(sport, anchor, TRI, CFG)
    assert anchor_from_split_s(sport, split, TRI, CFG) == pytest.approx(anchor, rel=1e-6)

def test_missing_fraction_for_an_event_type_is_a_config_error():
    with pytest.raises(ConfigError, match="swim_race_fraction_of_css"):
        predicted_split_s("swim", CSS, MARATHON, CFG)

def test_all_benchmarks_given():
    dists = sample_distributions("ironman_70_3")
    b = compute_baseline(Anchors(250, RUN, CSS), dists, CFG)
    assert list(b.sports) == ["swim", "bike", "run"]
    for sport, anchor in (("swim", CSS), ("bike", 250), ("run", RUN)):
        s = b.sports[sport]
        assert (s.extrapolated, s.anchor) == (False, anchor)
        assert s.split_s == pytest.approx(predicted_split_s(sport, anchor, TRI, CFG))
        assert s.z == pytest.approx(dists.segments[sport].time_to_z(s.split_s))
    assert b.anchors == Anchors(250, RUN, CSS)

def test_missing_sport_is_extrapolated_from_the_strongest_minus_the_penalty():
    dists = sample_distributions("ironman_70_3")
    b = compute_baseline(Anchors(250, RUN, None), dists, CFG)
    best = max(b.sports["bike"].z, b.sports["run"].z)
    swim = b.sports["swim"]
    assert swim.extrapolated is True and b.sports["bike"].extrapolated is False
    assert swim.z == pytest.approx(best - 0.5)
    assert swim.split_s == pytest.approx(dists.segments["swim"].z_to_time(best - 0.5))
    assert predicted_split_s("swim", swim.anchor, TRI, CFG) == pytest.approx(swim.split_s)
    assert b.anchors.css_speed_mps == swim.anchor and b.anchors.ftp_watts == 250

def test_extrapolation_from_a_single_benchmark():
    b = compute_baseline(Anchors(None, RUN, None), sample_distributions("ironman_70_3"), CFG)
    assert [s.extrapolated for s in b.sports.values()] == [True, True, False]
    assert b.sports["swim"].z == pytest.approx(b.sports["run"].z - 0.5)
    assert b.sports["bike"].z == pytest.approx(b.sports["run"].z - 0.5)

def test_extrapolated_z_respects_the_clamp():
    slow = Anchors(None, 1.0, None)                       # far slower than every stored run quantile
    b = compute_baseline(slow, sample_distributions("ironman_70_3"), CFG)
    assert b.sports["run"].z == pytest.approx(-Z_MAX)
    assert b.sports["bike"].z == pytest.approx(-Z_MAX)     # −Z_MAX − 0.5 clamps back to −Z_MAX

def test_no_benchmark_in_scope_is_an_error():
    with pytest.raises(ValueError, match="at least one benchmark"):
        compute_baseline(Anchors(250, None, 0.87), sample_distributions("marathon"), CFG)

def test_single_sport_event_uses_the_total_segment():
    dists = sample_distributions("marathon")
    b = compute_baseline(Anchors(None, RUN, None), dists, CFG)
    assert list(b.sports) == ["run"]
    assert b.sports["run"].z == pytest.approx(dists.segments["total"].time_to_z(42195 / (3.6 * 0.90)))

def test_in_range_athlete_is_not_clamped_and_both_splits_agree():
    b = compute_baseline(Anchors(250, RUN, CSS), sample_distributions("ironman_70_3"), CFG)
    for s in b.sports.values():
        assert s.clamped is False and s.benchmark_split_s == pytest.approx(s.split_s)

def test_athlete_slower_than_the_curve_is_flagged_and_uses_the_curve_split():
    dists = sample_distributions("ironman_70_3")
    b = compute_baseline(Anchors(None, 1.0, None), dists, CFG)
    run, bike = b.sports["run"], b.sports["bike"]
    assert run.clamped is True and run.z == pytest.approx(-Z_MAX)
    assert run.split_s == pytest.approx(9950)                       # the slowest stored run quantile
    assert run.benchmark_split_s == pytest.approx(21097.5 / 0.88)   # what the benchmark itself implies
    assert bike.clamped is True and bike.extrapolated is True and bike.benchmark_split_s is None
    assert bike.split_s == pytest.approx(dists.segments["bike"].z_to_time(bike.z))

def test_strongest_sport_at_the_top_clamp():
    b = compute_baseline(Anchors(None, 20.0, None), sample_distributions("ironman_70_3"), CFG)
    assert b.sports["run"].clamped is True and b.sports["run"].z == pytest.approx(Z_MAX)
    assert b.sports["bike"].z == pytest.approx(Z_MAX - 0.5) and b.sports["bike"].clamped is False
