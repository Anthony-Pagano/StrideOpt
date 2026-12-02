import pytest
from optimiser.config.loader import load_config
from optimiser.profile.anchors import compute_anchors
from optimiser.profile.schema import Benchmarks

CFG = load_config()
def anchors(**b): return compute_anchors(Benchmarks.model_validate(b), CFG)

def test_known_ftp_is_used_as_is_and_wins_over_twenty_minute_power():
    assert anchors(bike={"ftp_watts": 250}).ftp_watts == 250
    assert anchors(bike={"ftp_watts": 250, "twenty_min_power_watts": 300}).ftp_watts == 250

def test_ftp_from_twenty_minute_power():
    assert anchors(bike={"twenty_min_power_watts": 300}).ftp_watts == pytest.approx(285.0)

def test_run_threshold_from_ten_k():
    assert anchors(run={"ten_k_seconds": 2700}).run_threshold_speed_mps == pytest.approx(10000 / 2700 * 0.97)

def test_run_threshold_from_five_k():
    assert anchors(run={"five_k_seconds": 1200}).run_threshold_speed_mps == pytest.approx(5000 / 1200 * 0.94)

def test_ten_k_is_preferred_when_both_are_given():
    a = anchors(run={"five_k_seconds": 1200, "ten_k_seconds": 2700})
    assert a.run_threshold_speed_mps == pytest.approx(10000 / 2700 * 0.97)

def test_css_formula():
    assert anchors(swim={"css_400_seconds": 440, "css_200_seconds": 210}).css_speed_mps == pytest.approx(200 / 230)

def test_sports_without_benchmarks_have_no_anchor():
    a = anchors(bike={"ftp_watts": 250})
    assert (a.run_threshold_speed_mps, a.css_speed_mps) == (None, None)
    assert (a.for_sport("bike"), a.for_sport("swim")) == (250, None)
