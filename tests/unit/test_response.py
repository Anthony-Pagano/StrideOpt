import math, pytest
from hypothesis import given, strategies as st
from optimiser.config.loader import ConfigError
from optimiser.model.response import GainCurve, gain_curve, steady_state_fitness

PARAMS = {"family": "exponential", "gain_per_stimulus": {"bike": 0.0012}, "scale_z": {"bike": 0.6},
          "power_exponent": 2.0, "logistic_midpoint_z": {"bike": 0.8}}
def curve(family="exponential"): return gain_curve(PARAMS | {"family": family}, "bike")

@pytest.mark.parametrize("family, expected", [
    ("exponential", 0.0432 * math.exp(-0.5 / 0.6)),              # 0.018775
    ("power",       0.0432 * (1 + 0.5 / 0.6) ** -2),             # 0.012853
    ("logistic",    0.0432 / (1 + math.exp((0.5 - 0.8) / 0.6))), # 0.026890
])
def test_gain_values(family, expected):
    assert curve(family).gain(36.0, 0.5) == pytest.approx(expected)

def test_gain_literals():
    assert curve("exponential").gain(36.0, 0.5) == pytest.approx(0.018775, abs=1e-6)
    assert curve("power").gain(36.0, 0.5) == pytest.approx(0.012853, abs=1e-6)
    assert curve("logistic").gain(36.0, 0.5) == pytest.approx(0.026890, abs=1e-6)

@pytest.mark.parametrize("family, expected", [("exponential", 0.0432 / 0.6), ("power", 0.0432 * 2 / 0.6), ("logistic", 0.0432 / 2.4)])
def test_max_slope(family, expected):
    assert curve(family).max_slope(36.0) == pytest.approx(expected)

@pytest.mark.parametrize("family", ["exponential", "power", "logistic"])
@given(s=st.floats(0, 300), f=st.floats(0, 3), h=st.floats(1e-4, 0.5))
def test_gain_shrinks_with_fitness_no_faster_than_max_slope(family, s, f, h):
    c = curve(family)
    drop = c.gain(s, f) - c.gain(s, f + h)
    assert -1e-12 <= drop <= c.max_slope(s) * h + 1e-12
    assert c.gain(0.0, f) == 0.0 and c.gain(s, f) >= 0.0

def test_steady_state_matches_the_prototype_and_solves_its_equation():
    decay = math.exp(-1 / 42)
    f = steady_state_fitness(curve(), decay, 31.25)
    assert f == pytest.approx(0.593109, abs=1e-5)
    assert f * (1 - decay) == pytest.approx(curve().gain(31.25, f), abs=1e-10)

def test_steady_state_edges():
    decay = math.exp(-1 / 42)
    assert steady_state_fitness(curve(), decay, 0.0) == 0.0
    assert steady_state_fitness(curve(), decay, 60.0) > steady_state_fitness(curve(), decay, 30.0) > 0

@pytest.mark.parametrize("change", [{"family": "linear"}, {"scale_z": {"bike": 0.0}}, {"power_exponent": 0},
                                    {"gain_per_stimulus": {"bike": -0.001}}])
def test_bad_curve_parameters_are_config_errors(change):
    with pytest.raises(ConfigError, match="diminishing_returns"):
        gain_curve(PARAMS | change, "bike")


def test_steady_state_terminates_for_a_large_root():
    big = GainCurve(family="power", gain_per_stimulus=1.0, scale_z=1.0, power_exponent=0.01, logistic_midpoint_z=0.0)
    f = steady_state_fitness(big, 0.99, 99.0)                       # root far above 8192, where floats are wider than 1e-12
    assert f > 8192 and f * (1 - 0.99) == pytest.approx(big.gain(99.0, f), rel=1e-9)


def test_steady_state_refuses_a_non_finite_bracket():
    huge = GainCurve(family="exponential", gain_per_stimulus=1e308, scale_z=1.0, power_exponent=2.0, logistic_midpoint_z=0.0)
    with pytest.raises(ValueError, match="finite"):
        steady_state_fitness(huge, 0.5, 1e10)
