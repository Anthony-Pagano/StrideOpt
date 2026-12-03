import pytest
from data_fixtures import sample_distributions
from hypothesis import given, strategies as st
from physio_fixtures import fixture_distributions, physio_config
from optimiser.config.loader import ConfigError, load_config
from optimiser.events.quantiles import Z_MAX
from optimiser.events.types import event_type
from optimiser.profile.anchors import Anchors
from optimiser.profile.baseline import (anchor_from_split_s, bike_power_from_speed, bike_speed_from_power,
                                        compute_baseline, predicted_split_s)
from optimiser.profile.schema import RecentWeeklyHours

CFG = load_config()
BIKE_MODEL = CFG.value("bike_speed_model")
TRI, MARATHON = event_type("ironman_70_3"), event_type("marathon")
RUN, CSS = 3.6, 0.87
HOURS = RecentWeeklyHours(swim=9, bike=9, run=9)        # above every reference volume: no deficit, no carry-over
# The missing-benchmark rule is min(strongest − penalty, beginner_z + reference fitness); the beginner term does
# not depend on recent hours, so tests of the first term put the beginner term out of reach.
NO_BEGINNER_CAP = CFG.with_values({"beginner_z": 10.0})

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
    b = compute_baseline(Anchors(250, RUN, CSS), dists, CFG, HOURS)
    assert list(b.sports) == ["swim", "bike", "run"]
    for sport, anchor in (("swim", CSS), ("bike", 250), ("run", RUN)):
        s = b.sports[sport]
        assert (s.extrapolated, s.anchor) == (False, anchor)
        assert s.split_s == pytest.approx(predicted_split_s(sport, anchor, TRI, CFG))
        assert s.z == pytest.approx(dists.segments[sport].time_to_z(s.split_s))
    assert b.anchors == Anchors(250, RUN, CSS)

def test_missing_sport_is_extrapolated_from_the_strongest_minus_the_penalty():
    dists = sample_distributions("ironman_70_3")
    b = compute_baseline(Anchors(250, RUN, None), dists, NO_BEGINNER_CAP, HOURS)
    best = max(b.sports["bike"].z, b.sports["run"].z)
    swim = b.sports["swim"]
    assert swim.extrapolated is True and b.sports["bike"].extrapolated is False
    assert swim.z == pytest.approx(best - 0.5)
    assert swim.split_s == pytest.approx(dists.segments["swim"].z_to_time(best - 0.5))
    assert predicted_split_s("swim", swim.anchor, TRI, CFG) == pytest.approx(swim.split_s)
    assert b.anchors.css_speed_mps == swim.anchor and b.anchors.ftp_watts == 250

def test_extrapolation_from_a_single_benchmark():
    b = compute_baseline(Anchors(None, RUN, None), sample_distributions("ironman_70_3"), NO_BEGINNER_CAP, HOURS)
    assert [s.extrapolated for s in b.sports.values()] == [True, True, False]
    assert b.sports["swim"].z == pytest.approx(b.sports["run"].z - 0.5)
    assert b.sports["bike"].z == pytest.approx(b.sports["run"].z - 0.5)

def test_extrapolated_z_respects_the_clamp():
    slow = Anchors(None, 1.0, None)                       # far slower than every stored run quantile
    b = compute_baseline(slow, sample_distributions("ironman_70_3"), CFG, HOURS)
    assert b.sports["run"].z == pytest.approx(-Z_MAX)
    assert b.sports["bike"].z == pytest.approx(-Z_MAX)     # −Z_MAX − 0.5 clamps back to −Z_MAX

def test_a_missing_sport_never_starts_above_a_trained_beginner():
    # the strongest sport less the penalty would put the bike at z +1.83; the beginner term caps it
    b = compute_baseline(Anchors(None, 20.0, None), sample_distributions("ironman_70_3"), CFG, HOURS)
    reference = dict(zip(b.readiness.sports, b.readiness.reference))
    for sport in ("swim", "bike"):
        assert b.sports[sport].potential_z == pytest.approx(CFG.value("beginner_z") + reference[sport])
        assert b.sports[sport].z == b.sports[sport].potential_z                 # trained: no deficit, no carry-over

def test_no_benchmark_in_scope_is_an_error():
    with pytest.raises(ValueError, match="at least one benchmark"):
        compute_baseline(Anchors(250, None, 0.87), sample_distributions("marathon"), CFG, HOURS)

def test_single_sport_event_uses_the_total_segment():
    dists = sample_distributions("marathon")
    b = compute_baseline(Anchors(None, RUN, None), dists, CFG, HOURS)
    assert list(b.sports) == ["run"]
    assert b.sports["run"].z == pytest.approx(dists.segments["total"].time_to_z(42195 / (3.6 * 0.90)))

def test_in_range_athlete_is_not_clamped_and_both_splits_agree():
    b = compute_baseline(Anchors(250, RUN, CSS), sample_distributions("ironman_70_3"), CFG, HOURS)
    for s in b.sports.values():
        assert s.clamped is False and s.benchmark_split_s == pytest.approx(s.split_s)

def test_athlete_slower_than_the_curve_is_flagged_and_uses_the_curve_split():
    dists = sample_distributions("ironman_70_3")
    b = compute_baseline(Anchors(None, 1.0, None), dists, CFG, HOURS)
    run, bike = b.sports["run"], b.sports["bike"]
    assert run.clamped is True and run.z == pytest.approx(-Z_MAX)
    assert run.split_s == pytest.approx(9950)                       # the slowest stored run quantile
    assert run.benchmark_split_s == pytest.approx(21097.5 / 0.88)   # what the benchmark itself implies
    assert bike.clamped is True and bike.extrapolated is True and bike.benchmark_split_s is None
    assert bike.split_s == pytest.approx(dists.segments["bike"].z_to_time(bike.z))

def test_strongest_sport_at_the_top_clamp():
    b = compute_baseline(Anchors(None, 20.0, None), sample_distributions("ironman_70_3"), NO_BEGINNER_CAP, HOURS)
    assert b.sports["run"].clamped is True and b.sports["run"].z == pytest.approx(Z_MAX)
    assert b.sports["bike"].z == pytest.approx(Z_MAX - 0.5) and b.sports["bike"].clamped is False

# ---- starting estimate: potential, recent training, beginner rule (design sections 2, 3, 5) ----------

REPORTED = dict(anchors=Anchors(None, 5000 / 1440 * 0.94, 200 / 180),
                hours=RecentWeeklyHours(swim=1, bike=0, run=0))
REFERENCE_703 = {"swim": 2.0, "bike": 5.0, "run": 3.0}
TRAINED = Anchors(250, RUN, CSS)

def reported():
    return compute_baseline(REPORTED["anchors"], fixture_distributions("synthetic-703", "M", "18-24"),
                            physio_config(), REPORTED["hours"])

def finish(anchors, hours, event_id="synthetic-703"):
    """Sum of the starting splits (the transitions are fixed medians, so they cannot change a comparison)."""
    b = compute_baseline(anchors, fixture_distributions(event_id, "M", "18-24"), physio_config(),
                         RecentWeeklyHours(**hours))
    return sum(s.split_s for s in b.sports.values())

def test_the_reported_case_starts_as_the_design_predicts():
    b = reported().sports
    assert b["bike"].extrapolated and b["bike"].potential_z == pytest.approx(-0.84, abs=0.01)
    assert b["bike"].z == pytest.approx(-1.537, abs=0.005) and b["bike"].split_s == pytest.approx(12494, abs=5)   # 3:28:14
    assert b["run"].potential_split_s == pytest.approx(7345, abs=2)                                               # 2:02:25
    assert b["run"].z == pytest.approx(-0.944, abs=0.005) and b["run"].split_s == pytest.approx(8976, abs=5)      # 2:29:36
    assert b["swim"].split_s == pytest.approx(1846, abs=3)                                                        # 0:30:46
    assert b["bike"].split_s >= 3 * 3600 + 15 * 60 and b["run"].split_s >= 2 * 3600 + 20 * 60                     # acceptance 1

def test_the_reported_case_splits_its_start_into_potential_deficit_and_carryover():
    for s in reported().sports.values():
        assert s.z == s.potential_z - s.deficit_z - s.carryover_z
        assert s.deficit_z > 0.0
    b = reported().sports
    assert b["swim"].carryover_z == 0.0 and b["bike"].carryover_z > 0.0 and b["run"].carryover_z > 0.0

def test_beginner_anchor_is_the_ability_before_carryover():
    bike = reported().sports["bike"]
    dist = fixture_distributions("synthetic-703", "M", "18-24").segments["bike"]
    assert bike.anchor == pytest.approx(anchor_from_split_s("bike", dist.z_to_time(-1.5), event_type("ironman_70_3"), physio_config()), rel=1e-3)

def test_at_or_above_reference_nothing_changes():                       # acceptance 2, Review Focus 4
    dists = fixture_distributions("synthetic-703", "M", "18-24")
    at = compute_baseline(TRAINED, dists, physio_config(), RecentWeeklyHours(swim=2, bike=5, run=3))
    far = compute_baseline(TRAINED, dists, physio_config(), RecentWeeklyHours(swim=20, bike=20, run=20))
    for s in ("swim", "bike", "run"):
        assert at.sports[s].z == at.sports[s].potential_z == far.sports[s].z
        assert at.sports[s].deficit_z == at.sports[s].carryover_z == 0.0
        dist = dists.segments[s]
        assert at.sports[s].split_s == dist.z_to_time(dist.time_to_z(at.sports[s].benchmark_split_s))   # today's split_s
    # today's values, captured from the code before the starting estimate depended on recent training
    today = {"swim": (0.06453179665811071, 2298.8505747126437), "bike": (0.6352242164160823, 9643.163451453584),
             "run": (0.8191045948977022, 6659.564393939394)}
    for b in (at, far):
        assert {s: (v.z, v.split_s) for s, v in b.sports.items()} == today
        assert sum(v.split_s for v in b.sports.values()) == 18601.578420105623

@given(hours=st.tuples(*[st.floats(0, 12)] * 3), extra=st.tuples(*[st.floats(0, 3)] * 3),
       missing=st.sampled_from([None, "bike", "swim"]))
def test_more_recent_hours_is_never_slower(hours, extra, missing):      # acceptance 3
    anchors = {"bike": 250, "run": REPORTED["anchors"].run_threshold_speed_mps, "swim": REPORTED["anchors"].css_speed_mps}
    if missing is not None:
        anchors[missing] = None
    a = Anchors(anchors["bike"], anchors["run"], anchors["swim"])
    less = dict(zip(("swim", "bike", "run"), hours))
    more = {s: h + e for (s, h), e in zip(less.items(), extra)}
    assert finish(a, more) <= finish(a, less) + 1e-6

def test_no_jump_at_the_reference_volume_or_at_zero_hours():            # acceptance 4
    for sport in ("swim", "bike", "run"):
        below = REFERENCE_703 | {sport: REFERENCE_703[sport] - 1e-6}
        above = REFERENCE_703 | {sport: REFERENCE_703[sport] + 1e-6}
        assert finish(TRAINED, above) <= finish(TRAINED, below) < finish(TRAINED, above) + 1.0
    no_bike = REPORTED["anchors"]
    zero = {"swim": 1, "bike": 0, "run": 0}
    assert abs(finish(no_bike, zero) - finish(no_bike, zero | {"bike": 0.05})) < 60
    assert abs(finish(no_bike, zero) - finish(no_bike, zero | {"bike": 1e-6})) < 1

def test_a_marathon_runner_with_no_recent_running_starts_slower():       # acceptance 5
    dists = fixture_distributions("synthetic-marathon", "M", "18-24")
    b = compute_baseline(Anchors(None, RUN, None), dists, physio_config(), RecentWeeklyHours(swim=0, bike=0, run=0))
    run = b.sports["run"]
    assert list(b.sports) == ["run"] and run.carryover_z == 0.0 and run.deficit_z > 0.0
    assert dists.segments["total"].quantiles[0] < run.benchmark_split_s < dists.segments["total"].quantiles[98]
    assert run.potential_split_s == pytest.approx(run.benchmark_split_s)
    assert run.split_s > run.benchmark_split_s + 60                      # the conversion factors alone give the benchmark

def test_a_start_below_the_slowest_one_percent_is_capped_and_flagged():  # Review Focus 1
    dists = fixture_distributions("synthetic-703", "M", "18-24")
    dist = dists.segments["run"]
    slow = anchor_from_split_s("run", dist.z_to_time(-2.0), TRI, physio_config())   # inside the curve, near its slow end
    b = compute_baseline(Anchors(None, slow, None), dists, physio_config(), RecentWeeklyHours(swim=0, bike=0, run=0))
    run = b.sports["run"]
    assert run.potential_z == pytest.approx(-2.0, abs=1e-6) and dist.quantiles[0] < run.benchmark_split_s < dist.quantiles[98]
    assert run.z < -Z_MAX and run.clamped is True
    assert run.split_s == dist.quantiles[98]
