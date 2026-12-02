import dataclasses
from datetime import date

import pytest
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import ConfigError, load_config
from optimiser.events.quantiles import QuantileDistribution
from optimiser.model.physio_v1 import PhysioModelV1
from physio_fixtures import PINNED, marathon_model, physio_config, physio_inputs, tri_model

F0 = (0.320375, 0.593109, 0.528464)                      # swim, bike, run — from the M3 prototype
FAT0 = (371.4175, 255.1347, 62.1237)                     # overall, legs, upper
S0 = F0 + FAT0
DAY = date(2027, 1, 4)
CAT = load_catalogue()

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

@pytest.mark.parametrize("wid, expected, cost", [
    ("rest",              (0.312837, 0.579154, 0.516030, 321.973613, 208.886657, 48.381980), 0.165730),
    ("bike_easy_60",      (0.312837, 0.595230, 0.520506, 352.535634, 239.448678, 51.438182), 0.202361),
    ("run_threshold_60",  (0.312837, 0.583588, 0.548955, 379.114536, 283.204383, 54.078809), 0.244671),
    ("brick_90",          (0.312837, 0.606668, 0.540973, 400.924521, 297.065594, 56.242893), 0.272331),
    ("swim_threshold_45", (0.352657, 0.579154, 0.516030, 373.610649, 219.195818, 100.019016), 0.225495),
])
def test_step_from_the_initial_state(wid, expected, cost):
    r = tri_model().step(tri_model().initial_state(), DAY, CAT.by_id(wid))
    assert r.feasible is True
    assert r.next_state[:3] == pytest.approx(expected[:3], abs=1e-5)
    assert r.next_state[3:] == pytest.approx(expected[3:], abs=1e-3)
    assert r.cost == pytest.approx(cost, abs=1e-5)

def test_bike_session_transfers_to_run_but_not_to_swim():
    m = tri_model()
    rest = m.step(m.initial_state(), DAY, CAT.by_id("rest")).next_state
    ride = m.step(m.initial_state(), DAY, CAT.by_id("bike_easy_60")).next_state
    assert ride[0] == rest[0] and ride[1] > rest[1] and ride[2] > rest[2]

def test_overnight_is_the_rest_step():
    m = tri_model()
    assert m.overnight(m.initial_state()) == m.step(m.initial_state(), DAY, CAT.by_id("rest")).next_state

def test_step_does_not_depend_on_the_day():
    m = tri_model()
    w = CAT.by_id("run_tempo_45")
    assert m.step(m.initial_state(), DAY, w) == m.step(m.initial_state(), date(2031, 7, 9), w)

def test_sessions_beyond_the_athletes_tolerance_are_infeasible_at_the_start():
    m = tri_model()
    blocked = [w.id for w in physio_inputs().workouts if not m.step(m.initial_state(), DAY, w).feasible]
    assert blocked == ["bike_long_240", "run_long_120", "run_long_150", "swim_long_75"]
    r = m.step(m.initial_state(), DAY, CAT.by_id("bike_long_240"))
    assert (r.feasible, r.next_state, r.cost) == (False, None, 0.0)

def test_fatigue_cap_blocks_a_session_the_athlete_could_otherwise_do():
    m = tri_model()
    tired = F0 + (900.0, 0.0, 0.0)                         # overall fatigue at its cap
    assert m.step(m.initial_state(), DAY, CAT.by_id("brick_race_150")).feasible is True
    assert m.step(tired, DAY, CAT.by_id("brick_race_150")).feasible is False     # 780 after decay + 137 > 900
    assert m.step(tired, DAY, CAT.by_id("bike_easy_60")).feasible is True

def test_rest_is_feasible_even_far_above_the_caps():
    m = tri_model()
    wrecked = F0 + (5000.0, 5000.0, 5000.0)
    assert m.step(wrecked, DAY, CAT.by_id("rest")).feasible is True
    assert not any(m.step(wrecked, DAY, w).feasible for w in physio_inputs().workouts if w.id != "rest")

def test_workout_the_model_was_not_built_with_is_an_error():
    with pytest.raises(ValueError, match="bike_easy_60"):
        marathon_model().step(marathon_model().initial_state(), DAY, CAT.by_id("bike_easy_60"))

@pytest.mark.parametrize("name, value", [
    ("fitness_tau_days", {"swim": 42, "bike": 0, "run": 42}),
    ("fatigue_tau_days", {"overall": 7, "legs": -5, "upper": 4}),
    ("transfer", PINNED["transfer"] | {"bike": {"swim": 0.0, "bike": 1.0, "run": -0.25}}),
    ("fatigue_fitness_relief", -0.5),
    ("fatigue_cap", {"overall": 900, "legs": 0, "upper": 400}),
    ("session_tolerance", PINNED["session_tolerance"] | {"per_fitness_z": {"swim": 60, "bike": -100, "run": 70}}),
    ("fatigue_cost", PINNED["fatigue_cost"] | {"exponent": -1}),
    ("fatigue_cost", PINNED["fatigue_cost"] | {"weight": {"overall": -1.0, "legs": 0.5, "upper": 0.25}}),
    ("race_fatigue_penalty_z", PINNED["race_fatigue_penalty_z"] | {"run": {"overall": 0.3, "legs": -0.5, "upper": 0.0}}),
    ("recent_training", PINNED["recent_training"] | {"stimulus_per_hour": -50}),
    ("eps_fitness_minutes", {"swim": 1, "bike": 0, "run": 2}),
    ("eps_fatigue_boxes", {"overall": 15, "legs": 0, "upper": 5}),
    ("fitness_box_range_pct", {"slower": 5, "faster": 100}),
    ("fatigue_cap", {"overall": float("inf"), "legs": 800, "upper": 400}),
    ("fatigue_tau_days", {"overall": 1e18, "legs": 5, "upper": 4}),
    ("fitness_tau_days", {"swim": 42, "bike": 1e18, "run": 42}),
])
def test_config_that_would_break_the_contract_is_refused_naming_the_parameter(name, value):
    with pytest.raises(ConfigError, match=name):
        tri_model(**{name: value})

def test_values_outside_the_event_are_not_checked():
    # a marathon has no swim and no upper component, so their values are never used
    bad_swim = PINNED["session_tolerance"] | {"per_fitness_z": {"swim": -1, "bike": 120, "run": 70}}
    PhysioModelV1(physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000),
                  physio_config(session_tolerance=bad_swim))

def test_race_prediction_from_the_initial_state():
    m = tri_model()
    splits = m.race_splits(m.overnight(m.initial_state()))
    assert list(splits) == ["swim", "t1", "bike", "t2", "run"]
    assert (splits["swim"], splits["bike"], splits["run"]) == pytest.approx((2363.532, 9875.952, 6962.435), abs=0.05)
    assert (splits["t1"], splits["t2"]) == pytest.approx((300, 240), abs=3)
    assert m.race_performance(m.overnight(m.initial_state())) == pytest.approx(19741.919, abs=0.1)

def test_without_fatigue_the_prediction_is_the_baseline_finish():
    m = tri_model()
    fresh = m.initial_state()[:3] + (0.0, 0.0, 0.0)
    assert m.race_performance(fresh) == pytest.approx(physio_inputs().baseline_finish_seconds, abs=1e-6)

def test_marathon_prediction():
    m = marathon_model()
    assert list(m.race_splits(m.initial_state())) == ["run"]
    assert m.race_performance(m.overnight(m.initial_state())) == pytest.approx(13305.547, abs=0.1)

def test_dominates():
    m = tri_model()
    s = m.initial_state()
    fitter = (s[0] + 0.1,) + s[1:]
    fresher = s[:3] + (s[3] - 10,) + s[4:]
    assert m.dominates(s, s) and m.dominates(fitter, s) and m.dominates(fresher, s)
    assert not m.dominates(s, fitter) and not m.dominates(s, fresher)
    assert not m.dominates((s[0] + 0.1,) + s[1:3] + (s[3] + 10,) + s[4:], s)        # fitter but more tired

def test_default_eps_follows_the_spec_sizes():
    eps = tri_model().default_eps()
    assert eps.fitness[0] == pytest.approx((-0.321046, 0.664002, 0.145127), abs=1e-4)      # swim: 1 minute
    assert eps.fitness[1] == pytest.approx((0.061429, 1.544577, 0.104151), abs=1e-4)       # bike: 2 minutes
    assert eps.fitness[2] == pytest.approx((0.401618, 1.448384, 0.106467), abs=1e-4)       # run: 2 minutes
    assert [(round(w, 3), n) for w, n in eps.fatigue] == [(60.0, 15), (53.333, 15), (80.0, 5)]

def test_eps_scale_widens_every_box():
    one, two = tri_model().default_eps(), tri_model().default_eps(2.0)
    assert [f[2] for f in two.fitness] == pytest.approx([2 * f[2] for f in one.fitness])
    assert [n for _, n in two.fatigue] == [8, 8, 3]
    assert [n for _, n in tri_model().default_eps(0.5).fatigue] == [30, 30, 10]
    with pytest.raises(ValueError):
        tri_model().default_eps(0)

def test_box_key_of_the_initial_state_and_at_the_range_edges():
    m = tri_model()
    eps = m.default_eps()
    assert m.box_key(m.initial_state(), eps) == (1, 3, 2, 6, 4, 0)
    assert m.box_key((0.0,) * 6, eps) == (0, 0, 0, 0, 0, 0)
    assert m.box_key((9.0, 9.0, 9.0, 9e9, 9e9, 9e9), eps) == (6, 14, 9, 14, 14, 4)     # range is fixed (P4)

def test_flat_curve_cannot_size_a_box():
    x = physio_inputs()
    flat = dict(x.distributions.segments) | {"swim": QuantileDistribution((2300.0,) * 99)}
    broken = dataclasses.replace(x, distributions=dataclasses.replace(x.distributions, segments=flat))
    with pytest.raises(ValueError) as err:
        PhysioModelV1(broken, physio_config())
    assert "flat" in str(err.value) and "swim" in str(err.value)
