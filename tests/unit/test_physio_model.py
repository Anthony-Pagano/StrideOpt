import dataclasses
from datetime import date

import pytest
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import ConfigError, load_config
from optimiser.events.quantiles import Z_MAX, QuantileDistribution
from optimiser.model.physio_v1 import PhysioEps, PhysioModelV1
from optimiser.planning.plan import build_problem, replay
from optimiser.search.batch import solve_batch
from optimiser.search.dp import solve
from physio_fixtures import (PINNED, marathon_model, physio_config, physio_inputs, reported_inputs, reported_model,
                             tri_model)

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
    # the example athlete trains 1.5 / 4 / 2.5 h a week, below the 70.3 reference of 2 / 5 / 3, so the floor sits the
    # reference fitness below the potential (was (-0.369421, -0.123439, 0.160867): potential - fitness now)
    assert m.z_floor == pytest.approx((-0.433161, -0.190759, 0.104837), abs=1e-5)
    assert m.z_floor == pytest.approx(tuple(p - r for p, r in zip(
        (physio_inputs().baseline.sports[s].potential_z for s in m.sports), m.readiness.reference)), abs=1e-12)

def test_floor_plus_initial_fitness_less_carryover_is_the_baseline_z():
    m, x = tri_model(), physio_inputs()
    carryover = m.readiness.carryover_penalty(m.initial_state()[:3])
    for i, sport in enumerate(m.sports):
        assert m.z_floor[i] + m.initial_state()[i] - carryover[i] == pytest.approx(x.baseline.sports[sport].z)

def test_marathon_ignores_recent_hours_in_other_sports():
    m = marathon_model()
    assert m.initial_state() == pytest.approx((0.438521, 118.5457, 113.1762), abs=1e-3)
    assert m.z_floor == pytest.approx((-0.004638,), abs=1e-5)     # was 0.190443: 2.5 h of running against a reference of 5

def test_athlete_with_no_recent_training():
    x = physio_inputs(recent_weekly_hours={"swim": 0, "bike": 0, "run": 0})
    m = PhysioModelV1(x, physio_config())
    assert m.initial_state() == (0.0,) * 6
    assert m.z_floor == pytest.approx(tuple(x.baseline.sports[s].potential_z - r
                                            for s, r in zip(m.sports, m.readiness.reference)))
    assert m.z_floor == pytest.approx(tuple(x.baseline.sports[s].z + x.baseline.sports[s].carryover_z for s in m.sports))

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
    # the acute:chronic limit alone would block the ride below (811 / 372 = 2.2 > 1.5), so it is lifted to isolate the cap
    m = tri_model(acwr_max=1e9)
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
    # slower than before (2363.532, 9875.952, 6962.435; 19741.919): the example athlete trains below the reference
    assert (splits["swim"], splits["bike"], splits["run"]) == pytest.approx((2390.681, 9977.537, 7117.366), abs=0.05)
    assert (splits["t1"], splits["t2"]) == pytest.approx((300, 240), abs=3)
    assert m.race_performance(m.overnight(m.initial_state())) == pytest.approx(20025.584, abs=0.1)

def test_without_fatigue_the_prediction_is_the_baseline_finish():
    for m, x in ((tri_model(), physio_inputs()), (reported_model(), reported_inputs())):
        fresh = m.initial_state()[:3] + (0.0, 0.0, 0.0)
        assert m.race_performance(fresh) == pytest.approx(x.baseline_finish_seconds, abs=1e-6)
        splits = m.race_splits(fresh)
        assert all(splits[s] == pytest.approx(x.baseline.sports[s].split_s, abs=1e-6) for s in m.sports)

def test_fifteen_weeks_of_rest_does_not_meet_the_reported_goal():         # acceptance 1
    inputs = reported_inputs()
    m = PhysioModelV1(inputs, physio_config())
    problem = build_problem(inputs, m, physio_config())
    state, _ = replay(m, problem, ["rest"] * problem.num_days)
    assert problem.num_days == 106 and problem.goal_seconds == 21600
    assert m.race_performance(state) > 21600

def test_training_at_the_reference_reaches_the_potential():
    for m, x in ((reported_model(), reported_inputs()), (tri_model(), physio_inputs())):
        at_reference = tuple(m.readiness.reference) + (0.0,) * len(m.components)
        splits = m.race_splits(at_reference)
        for s in m.sports:
            assert splits[s] == pytest.approx(x.baseline.sports[s].potential_split_s, rel=1e-9)
    assert reported_inputs().baseline.sports["bike"].potential_z == pytest.approx(-0.84, abs=0.01)   # beginner + reference

def test_a_weak_earlier_leg_slows_the_run():                              # acceptance 6
    def run_split(bike_hours, **config):
        x = physio_inputs(recent_weekly_hours={"swim": 1.5, "bike": bike_hours, "run": 2.5})
        m = PhysioModelV1(x, physio_config(**config))
        return m.race_splits(m.initial_state())["run"]
    gap = run_split(0) - run_split(5)
    gap_without_carryover = run_split(0, race_carryover_z={}) - run_split(5, race_carryover_z={})
    assert gap > 0 and gap > gap_without_carryover + 60                  # 0.6 z of carry-over is minutes, not seconds

def test_a_carryover_penalty_falls_as_the_earlier_leg_gets_fitter():
    m = reported_model()
    fresh = m.initial_state()[:3] + (0.0, 0.0, 0.0)
    fitter_bike = (fresh[0], fresh[1] + 0.3) + fresh[2:]
    assert m.race_splits(fitter_bike)["run"] < m.race_splits(fresh)["run"]
    assert m.race_splits(fitter_bike)["swim"] == m.race_splits(fresh)["swim"]

# today's values for a trained athlete (every benchmark, recent hours at or above the 70.3 reference of 2 / 5 / 3),
# captured from the code before the starting estimate depended on recent training
TRAINED_TODAY = {
    (2, 5, 3): dict(
        z_floor=(-0.4331606822054257, -0.1907585352726306, 0.10483717993692998),
        initial=(0.3841146955266284, 0.6604277920534969, 0.5844942882274328,
                 457.09677147588127, 309.32715347990967, 79.62783324970249)),
    (20, 20, 20): dict(
        z_floor=(-1.1713780533948213, -0.707763398002323, -0.5213980913271647),
        initial=(1.122332066716024, 1.1774326547831893, 1.2107295594915275,
                 2383.03454558872, 1451.8421533239004, 578.2533411113408)),
}
TRAINED_EPS_TODAY = PhysioEps(
    fitness=((-0.3210464605998334, 0.6640021059561457, 0.14512655045358666),
             (0.06142940800223542, 1.5445765959740765, 0.10415093647394809),
             (0.4016182158447014, 1.448384113498292, 0.10646744998039406)),
    fatigue=((60.0, 15), (53.333333333333336, 15), (80.0, 5)))

@pytest.mark.parametrize("hours", list(TRAINED_TODAY))
def test_trained_athlete_floor_and_boxes_are_unchanged(hours):
    x = physio_inputs(recent_weekly_hours=dict(zip(("swim", "bike", "run"), hours)))
    m = PhysioModelV1(x, physio_config())
    assert x.baseline_finish_seconds == 19156.45890599904
    assert m.initial_state() == TRAINED_TODAY[hours]["initial"]
    assert m.z_floor == TRAINED_TODAY[hours]["z_floor"]
    assert m.z_floor == tuple(x.baseline.sports[s].potential_z - f for s, f in zip(m.sports, m.initial_state()))
    assert m.default_eps(1.0) == TRAINED_EPS_TODAY
    # the box range as the code built it before the change, from the baseline split and z
    expected = []
    for s, dist, minutes in zip(m.sports, m._sport_curve, (1, 2, 2)):
        b = x.baseline.sports[s]
        expected.append((dist.time_to_z(b.split_s * 1.05), dist.time_to_z(b.split_s * 0.88),
                         minutes / dist.minutes_per_z(b.z)))
    assert m.default_eps(1.0).fitness == tuple(expected)

def test_a_start_below_the_curve_still_builds_and_predicts():             # Review Focus 1
    x = physio_inputs(benchmarks={"run": {"ten_k_seconds": 4500}}, recent_weekly_hours={"swim": 0, "bike": 0, "run": 0})
    run = x.baseline.sports["run"]
    assert run.z < -Z_MAX and run.clamped is True and run.split_s == x.distributions.segments["run"].quantiles[98]
    m = PhysioModelV1(x, physio_config())
    eps = m.default_eps(1.0)
    for lo, hi, width in eps.fitness:
        assert lo < hi and width > 0
    rested, _ = replay(m, build_problem(x, m, physio_config()), ["rest"] * 7)
    assert 0 < m.race_performance(rested) < float("inf")
    trained = m.step(m.initial_state(), DAY, CAT.by_id("run_easy_45")).next_state
    assert m.race_performance(trained) <= m.race_performance(m.overnight(m.initial_state()))
    assert all(k >= 0 for k in m.box_key(m.initial_state(), eps))

def test_a_start_below_the_curve_keeps_training_gains_in_separate_boxes():   # Review Focus 1, fix round 1
    x = physio_inputs(benchmarks={"run": {"ten_k_seconds": 4500}}, recent_weekly_hours={"swim": 0, "bike": 0, "run": 0})
    m = PhysioModelV1(x, physio_config())
    starts = [f + g for f, g in zip(m.z_floor, m.initial_state())]
    assert max(starts) < -Z_MAX - 0.3                                       # every sport starts below the curve
    fatigue = (0.0,) * len(m.components)
    # Before the fix every state below the cap shared box 0. At scale 4 a fitness box is 0.35-0.54 z wide, so
    # 0.3 cannot change a key there whatever the range; 0.3 is checked at scale 1 and 0.6 at scale 4.
    for scale, gain in ((1.0, 0.3), (4.0, 0.6)):
        eps = m.default_eps(scale)
        assert [lo for lo, _, _ in eps.fitness] == pytest.approx(starts)     # the range reaches down to the start
        rested, trained = m.box_key((0.0,) * 3 + fatigue, eps), m.box_key((gain,) * 3 + fatigue, eps)
        assert all(a != b for a, b in zip(rested[:3], trained[:3]))
    eps = m.default_eps(4.0)
    p = dataclasses.replace(build_problem(x, m, physio_config()), num_days=7, rules=None)
    got, ref = solve_batch(p, eps), solve(p, "eps", eps)
    assert (got.schedule, got.meta.labels_per_layer) == (ref.schedule, ref.meta.labels_per_layer)
    assert got.total_cost == pytest.approx(ref.total_cost, rel=1e-9, abs=1e-12)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, rel=1e-12)

def test_the_box_range_starts_at_the_models_own_floor_plus_initial_fitness():
    # a model whose reference volume differs from the one prepare_inputs used: the range follows the model
    reference = PINNED["reference_weekly_hours"] | {"ironman_70_3": {"swim": 3, "bike": 6, "run": 4}}
    x = physio_inputs()
    m = PhysioModelV1(x, physio_config(reference_weekly_hours=reference))
    eps = m.default_eps(1.0)
    for i, (sport, dist, minutes) in enumerate(zip(m.sports, m._sport_curve, (1, 2, 2))):
        start = m.z_floor[i] + m.initial_state()[i]
        assert start == pytest.approx(x.baseline.sports[sport].potential_z - m.readiness.deficit()[i], abs=1e-12)
        assert start < x.baseline.sports[sport].potential_z - x.baseline.sports[sport].deficit_z   # not the inputs' deficit
        lo, hi, width = eps.fitness[i]
        assert lo == pytest.approx(dist.time_to_z(dist.z_to_time(start) * 1.05), abs=1e-12)
        assert width == pytest.approx(minutes / dist.minutes_per_z(start), rel=1e-12)

def test_a_single_sport_athlete_with_no_recent_training():
    x = physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000,
                      recent_weekly_hours={"swim": 0, "bike": 0, "run": 0})
    m = PhysioModelV1(x, physio_config())
    assert m.initial_state() == (0.0, 0.0, 0.0)
    assert m.race_performance(m.initial_state()) == pytest.approx(x.baseline_finish_seconds, abs=1e-6)
    assert x.baseline.sports["run"].deficit_z == m.readiness.reference[0] > 0
    ((lo, hi, width),) = m.default_eps(1.0).fitness
    assert lo <= m.z_floor[0] < hi and width > 0
    assert m.box_key(m.initial_state(), m.default_eps(1.0))[0] >= 0

def test_marathon_prediction():
    m = marathon_model()
    assert list(m.race_splits(m.initial_state())) == ["run"]
    assert m.race_performance(m.overnight(m.initial_state())) == pytest.approx(13805.691, abs=0.1)   # was 13305.547: 2.5 h vs 5 h reference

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
    # the example athlete starts below its potential, so each range now reaches lower (was -0.321046, 0.061429,
    # 0.401618) and the widths are taken at the lower start; the top end is still set by the potential
    assert eps.fitness[0] == pytest.approx((-0.383989, 0.664002, 0.143998), abs=1e-4)      # swim: 1 minute
    assert eps.fitness[1] == pytest.approx((-0.005600, 1.544577, 0.103082), abs=1e-4)      # bike: 2 minutes
    assert eps.fitness[2] == pytest.approx((0.344992, 1.448384, 0.105290), abs=1e-4)       # run: 2 minutes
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
    assert m.box_key((9.0, 9.0, 9.0, 9e9, 9e9, 9e9), eps) == (7, 15, 10, 14, 14, 4)    # range is fixed (P4); was (6, 14, 9, ...) before the range reached down to the start

def test_flat_curve_cannot_size_a_box():
    x = physio_inputs()
    flat = dict(x.distributions.segments) | {"swim": QuantileDistribution((2300.0,) * 99)}
    broken = dataclasses.replace(x, distributions=dataclasses.replace(x.distributions, segments=flat))
    with pytest.raises(ValueError) as err:
        PhysioModelV1(broken, physio_config())
    assert "flat" in str(err.value) and "swim" in str(err.value)
