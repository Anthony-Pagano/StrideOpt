import pytest

from optimiser.config.loader import ConfigError
from optimiser.events.types import event_type
from optimiser.model.readiness import compute_readiness, steady_state_levels
from optimiser.profile.schema import RecentWeeklyHours
from physio_fixtures import physio_config, physio_inputs, tri_model


def test_levels_match_the_model_initial_fitness():
    # steady_state_levels must reproduce, bit for bit, the initial fitness PhysioModelV1 computes today
    m = tri_model()
    hours = physio_inputs().profile.recent_weekly_hours
    levels = steady_state_levels(m.sports, {s: getattr(hours, s) for s in m.sports}, physio_config())
    assert levels == m.initial_state()[:len(m.sports)]


def test_reference_for_the_70_3():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=0, run=0), physio_config())
    assert r.sports == ("swim", "bike", "run")
    assert r.reference == pytest.approx((0.384, 0.660, 0.584), abs=1e-3)
    assert r.now == pytest.approx((0.243, 0.0, 0.0), abs=1e-3)
    assert r.deficit() == pytest.approx((0.141, 0.660, 0.584), abs=1e-3)


def test_carryover_penalty_for_the_reported_case():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=0, run=0), physio_config())
    swim, bike, run = r.carryover_penalty(r.now)
    assert swim == 0.0
    assert bike == pytest.approx(0.1 * (1 - r.now[0] / r.reference[0]))
    assert run == pytest.approx(0.6)                      # bike shortfall is 1; swim→run is 0


def test_no_penalty_at_or_above_reference_fitness():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=9, bike=9, run=9), physio_config())
    assert r.deficit() == (0.0, 0.0, 0.0)
    assert r.carryover_penalty(r.now) == (0.0, 0.0, 0.0)


def test_zero_hours_everywhere_is_finite():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=0, bike=0, run=0), physio_config())
    assert r.now == (0.0, 0.0, 0.0)
    assert r.carryover_penalty(r.now) == pytest.approx((0.0, 0.1, 0.6))


def test_single_sport_event_has_no_carryover():
    r = compute_readiness(event_type("marathon"), RecentWeeklyHours(swim=0, bike=0, run=0), physio_config())
    assert r.sports == ("run",) and r.carryover == ((0.0,),) and r.carryover_penalty((0.0,)) == (0.0,)


def test_penalty_falls_as_fitness_rises():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=0, bike=0, run=0), physio_config())
    low, high = r.carryover_penalty((0.0, 0.1, 0.0)), r.carryover_penalty((0.0, 0.3, 0.0))
    assert high[2] < low[2]


@pytest.mark.parametrize("overrides, fragment", [
    ({"reference_weekly_hours": {"marathon": {"run": 5}}}, "ironman_70_3"),                       # event missing
    ({"reference_weekly_hours": {"ironman_70_3": {"swim": 2, "bike": 5}}}, "run"),                # sport missing
    ({"reference_weekly_hours": {"ironman_70_3": {"swim": 2, "bike": -1, "run": 3}}}, "bike"),    # negative
    ({"race_carryover_z": {"ironman_70_3": {"run": {"bike": 0.2}}}}, "run"),                      # later → earlier
    ({"race_carryover_z": {"ironman_70_3": {"bike": {"run": -0.1}}}}, "bike"),                    # negative
    ({"reference_weekly_hours": {"ironman_70_3": {"swim": 0, "bike": 5, "run": 3}}}, "swim"),     # carry-over from a sport with reference fitness 0
    ({"beginner_z": float("nan")}, "beginner_z"),
])
def test_unusable_configuration_is_a_config_error(overrides, fragment):
    with pytest.raises(ConfigError) as e:
        compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=1, run=1), physio_config(**overrides))
    assert fragment in str(e.value)
