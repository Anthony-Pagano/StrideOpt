import math, pytest
from statistics import NormalDist
from data_fixtures import linear_quantiles
from optimiser.events.quantiles import LEVELS, Z_MAX, QuantileDistribution

LINEAR = QuantileDistribution(linear_quantiles(1000, 2000))      # 1010, 1020, …, 1990

def test_levels():
    assert len(LEVELS) == 99 and LEVELS[0] == 0.01 and LEVELS[49] == 0.5 and LEVELS[98] == 0.99

def test_median_time_is_z_zero():
    assert LINEAR.median == 1500
    assert LINEAR.time_to_z(1500) == pytest.approx(0, abs=1e-9)

def test_interior_time():
    assert LINEAR.time_to_z(1255) == pytest.approx(NormalDist().inv_cdf(0.745))
    assert LINEAR.time_to_z(1255) == pytest.approx(0.659, abs=1e-3)

def test_faster_is_higher_z():
    assert LINEAR.time_to_z(1300) > LINEAR.time_to_z(1700)

def test_times_outside_the_stored_range_are_clamped():
    assert LINEAR.time_to_z(1010) == pytest.approx(Z_MAX)
    assert LINEAR.time_to_z(900) == pytest.approx(Z_MAX)
    assert LINEAR.time_to_z(1990) == pytest.approx(-Z_MAX)
    assert LINEAR.time_to_z(5000) == pytest.approx(-Z_MAX)

def test_z_to_time_and_its_clamp():
    assert LINEAR.z_to_time(0) == pytest.approx(1500)
    assert LINEAR.z_to_time(10) == pytest.approx(1010)
    assert LINEAR.z_to_time(-10) == pytest.approx(1990)

def test_tied_quantiles_take_the_mean_level():
    q = [1000 + 10 * i for i in range(1, 50)] + [1500] * 5 + [1500 + 10 * (i - 54) for i in range(55, 100)]
    d = QuantileDistribution(tuple(q))                         # levels 0.50 … 0.54 all hold 1500
    assert d.time_to_z(1500) == pytest.approx(NormalDist().inv_cdf(0.48))
    assert d.time_to_z(1495) > d.time_to_z(1500) > d.time_to_z(1505)

def test_minutes_per_z():
    assert LINEAR.minutes_per_z(0) == pytest.approx(6.64, abs=0.02)     # 1000 s · φ(0) ≈ 399 s per z
    assert LINEAR.minutes_per_z(Z_MAX) > 0                              # one-sided at the clamp
    assert QuantileDistribution((1200.0,) * 99).minutes_per_z(0) == 0

@pytest.mark.parametrize("bad", [
    linear_quantiles(1000, 2000)[:98],                          # wrong length
    tuple(reversed(linear_quantiles(1000, 2000))),              # decreasing
    (math.nan,) + linear_quantiles(1000, 2000)[1:],             # not finite
    (0.0,) + linear_quantiles(1000, 2000)[1:],                  # not positive
])
def test_invalid_quantiles_are_rejected(bad):
    with pytest.raises(ValueError):
        QuantileDistribution(bad)

def test_minutes_per_z_outside_the_z_range_uses_the_slope_at_the_clamp():
    assert LINEAR.minutes_per_z(Z_MAX + 0.1) == LINEAR.minutes_per_z(Z_MAX) > 0
    assert LINEAR.minutes_per_z(10) == LINEAR.minutes_per_z(Z_MAX)
    assert LINEAR.minutes_per_z(-10) == LINEAR.minutes_per_z(-Z_MAX) > 0

@pytest.mark.parametrize("method", ["time_to_z", "z_to_time", "minutes_per_z"])
def test_nan_input_is_an_error(method):
    with pytest.raises(ValueError):
        getattr(LINEAR, method)(math.nan)

def test_infinite_inputs_still_clamp():
    assert LINEAR.time_to_z(math.inf) == pytest.approx(-Z_MAX)
    assert LINEAR.time_to_z(-math.inf) == pytest.approx(Z_MAX)
    assert LINEAR.z_to_time(math.inf) == pytest.approx(1010)
    assert LINEAR.z_to_time(-math.inf) == pytest.approx(1990)

def test_ties_at_the_ends_take_the_clamp_level():
    q = [1000.0] * 5 + [1000 + 10 * (i - 5) for i in range(6, 100)]
    d = QuantileDistribution(tuple(q))
    assert d.time_to_z(1000) == pytest.approx(Z_MAX)                 # clamp wins over the mean-of-levels rule
    assert d.time_to_z(1000.001) < d.time_to_z(1000)
