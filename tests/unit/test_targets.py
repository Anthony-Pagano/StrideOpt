import pytest
from optimiser.catalogue.schema import load_catalogue
from optimiser.profile.anchors import Anchors
from optimiser.profile.targets import absolute_segments, format_target

RUN = 10000 / 2700 * 0.97            # 3.593 m/s -> 4:38/km
CSS = 200 / 230                      # 0.870 m/s -> 1:55/100m
ALL = Anchors(ftp_watts=250, run_threshold_speed_mps=RUN, css_speed_mps=CSS)
CAT = load_catalogue()

@pytest.mark.parametrize("sport, pct, anchor, expected", [
    ("bike", 80, 250, "200 W"),
    ("bike", 112, 250, "280 W"),
    ("run", 100, RUN, "4:38/km"),
    ("run", 70, RUN, "6:38/km"),
    ("swim", 100, CSS, "1:55/100m"),
    ("swim", 96, CSS, "2:00/100m"),          # 119.8 s rounds to 120 -> 2:00, not 1:60
    ("run", 100, 1000 / 59.6, "1:00/km"),    # 59.6 s rounds to 60 -> 1:00, not 0:60
])
def test_format_target(sport, pct, anchor, expected):
    assert format_target(sport, pct, anchor) == expected

def test_interval_workout_segments():
    segs = absolute_segments(CAT.by_id("bike_vo2_60"), ALL)
    assert [(s.sport, s.duration_s, s.repeats, s.recovery_s, s.target) for s in segs] == [
        ("bike", 900, 1, 0, "150 W"), ("bike", 240, 5, 240, "280 W"), ("bike", 300, 1, 0, "150 W")]

def test_brick_uses_each_segments_own_sport():
    segs = absolute_segments(CAT.by_id("brick_90"), ALL)
    assert [(s.sport, s.target) for s in segs] == [("bike", "188 W"), ("run", "5:27/km")]

def test_rest_has_no_segments():
    assert absolute_segments(CAT.by_id("rest"), ALL) == ()

def test_missing_anchor_names_the_sport():
    with pytest.raises(ValueError, match="swim"):
        absolute_segments(CAT.by_id("swim_easy_30"), Anchors(250, RUN, None))
