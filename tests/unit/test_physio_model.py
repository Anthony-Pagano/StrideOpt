import pytest
from optimiser.config.loader import ConfigError, load_config
from optimiser.model.physio_v1 import PhysioModelV1
from physio_fixtures import PINNED, marathon_model, physio_config, physio_inputs, tri_model

F0 = (0.320375, 0.593109, 0.528464)                      # swim, bike, run — from the M3 prototype
FAT0 = (371.4175, 255.1347, 62.1237)                     # overall, legs, upper
S0 = F0 + FAT0

def test_pinned_values_match_the_yaml_today():
    cfg = load_config()
    for name, value in PINNED.items():
        assert cfg.value(name) == value, name

def test_scope_for_a_triathlon_and_a_marathon():
    assert (tri_model().sports, tri_model().components) == (("swim", "bike", "run"), ("overall", "legs", "upper"))
    assert (marathon_model().sports, marathon_model().components) == (("run",), ("overall", "legs"))

def test_initial_state_of_the_example_athlete():
    m = tri_model()
    assert m.initial_state() == pytest.approx(S0, abs=1e-3)
    assert m.initial_state()[:3] == pytest.approx(F0, abs=1e-5)
    assert m.z_floor == pytest.approx((-0.369421, -0.123439, 0.160867), abs=1e-5)

def test_floor_plus_initial_fitness_is_the_baseline_z():
    m, x = tri_model(), physio_inputs()
    for i, sport in enumerate(m.sports):
        assert m.z_floor[i] + m.initial_state()[i] == pytest.approx(x.baseline.sports[sport].z)

def test_marathon_ignores_recent_hours_in_other_sports():
    m = marathon_model()
    assert m.initial_state() == pytest.approx((0.438521, 118.5457, 113.1762), abs=1e-3)
    assert m.z_floor == pytest.approx((0.190443,), abs=1e-5)

def test_athlete_with_no_recent_training():
    x = physio_inputs(recent_weekly_hours={"swim": 0, "bike": 0, "run": 0})
    m = PhysioModelV1(x, physio_config())
    assert m.initial_state() == (0.0,) * 6
    assert m.z_floor == pytest.approx(tuple(x.baseline.sports[s].z for s in m.sports))

def test_initial_state_ignores_its_arguments_and_is_stable():
    m = tri_model()
    assert m.initial_state("anything", object()) == m.initial_state()

def test_config_that_breaks_monotonicity_is_refused():
    steep = PINNED["diminishing_returns"] | {"gain_per_stimulus": {"swim": 0.0012, "bike": 0.01, "run": 0.0012}}
    with pytest.raises(ConfigError) as err:                # 0.01 · 169 / 0.6 = 2.8 > λ
        tri_model(diminishing_returns=steep)
    assert "diminishing_returns" in str(err.value) and "bike" in str(err.value)

@pytest.mark.parametrize("family", ["power", "logistic"])
def test_other_gain_families_build(family):
    m = tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": family})
    assert all(f > 0 for f in m.initial_state()[:3])
