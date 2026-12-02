import pytest
from hypothesis import given, strategies as st
from data_fixtures import linear_quantiles
from optimiser.events.quantiles import QuantileDistribution

LINEAR = QuantileDistribution(linear_quantiles(1000, 2000))

@st.composite
def distributions(draw):
    start = draw(st.integers(100, 10_000))
    steps = draw(st.lists(st.integers(0, 50), min_size=98, max_size=98))    # zeros give ties
    values = [float(start)]
    for s in steps:
        values.append(values[-1] + s)
    return QuantileDistribution(tuple(values))

@given(distributions(), st.floats(50, 20_000), st.floats(50, 20_000))
def test_time_to_z_never_rewards_a_slower_time(dist, t1, t2):
    fast, slow = min(t1, t2), max(t1, t2)
    assert dist.time_to_z(fast) >= dist.time_to_z(slow)

@given(st.floats(1010, 1990))
def test_round_trip_inside_the_range(t):
    assert LINEAR.z_to_time(LINEAR.time_to_z(t)) == pytest.approx(t, abs=1e-6)

@given(distributions(), st.floats(-4, 4), st.floats(-4, 4))
def test_z_to_time_never_rewards_a_lower_z(dist, z1, z2):
    lo, hi = min(z1, z2), max(z1, z2)
    assert dist.z_to_time(hi) <= dist.z_to_time(lo)
