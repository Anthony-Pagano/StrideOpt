import pytest

from optimiser.config.loader import ConfigError
from optimiser.events.types import event_type
from optimiser.model.readiness import compute_readiness, steady_state_levels
from optimiser.profile.schema import RecentWeeklyHours
from optimiser.model.physio_v1 import PhysioModelV1
from physio_fixtures import marathon_model, physio_config, physio_inputs, tri_model


def test_levels_match_the_model_initial_fitness():
    # steady_state_levels must reproduce, bit for bit, the initial fitness PhysioModelV1 computes today
    m = tri_model()
    hours = physio_inputs().profile.recent_weekly_hours
    levels = steady_state_levels(m.sports, {s: getattr(hours, s) for s in m.sports}, physio_config())
    assert levels == m.initial_state()[:len(m.sports)]


def test_levels_match_for_zero_hours_and_for_the_marathon_model():
    zero = PhysioModelV1(physio_inputs(recent_weekly_hours={"swim": 0, "bike": 0, "run": 0}), physio_config())
    assert steady_state_levels(zero.sports, {}, physio_config()) == zero.initial_state()[:3]
    assert zero.initial_state()[:3] == (0.0, 0.0, 0.0)
    m = marathon_model()
    hours = physio_inputs().profile.recent_weekly_hours
    levels = steady_state_levels(m.sports, {"run": hours.run}, physio_config())
    assert levels == m.initial_state()[:1]


def test_reference_for_the_70_3():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=0, run=0), physio_config())
    assert r.sports == ("swim", "bike", "run")
    assert r.reference == pytest.approx((0.384, 0.660, 0.584), abs=1e-3)
    assert r.now == pytest.approx((0.243, 0.0, 0.0), abs=1e-3)
    assert r.deficit() == pytest.approx((0.141, 0.660, 0.584), abs=1e-3)


def test_training_shortfall_is_linear_in_the_sports_own_hours():
    # 1 − recent hours / reference hours per sport (2 / 5 / 3 for the 70.3), never below 0; no credit from other sports
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=2.5, run=6), physio_config())
    assert r.recent_hours == (1.0, 2.5, 6.0) and r.reference_hours == (2.0, 5.0, 3.0)
    assert r.training_shortfall() == (0.5, 0.5, 0.0)
    zero = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=0, bike=0, run=20), physio_config())
    assert zero.training_shortfall() == (1.0, 1.0, 0.0)          # 20 h of running gives the bike no credit


def test_training_shortfall_is_0_for_a_sport_with_no_reference_hours():
    config = physio_config(reference_weekly_hours={"ironman_70_3": {"swim": 2, "bike": 5, "run": 0}})
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=0, bike=0, run=0), config)
    assert r.training_shortfall() == (1.0, 1.0, 0.0)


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
    ({"reference_weekly_hours": {"ironman_70_3": {"swim": True, "bike": 5, "run": 3}}}, "swim"),   # bool
    ({"reference_weekly_hours": {"ironman_70_3": {"swim": 2, "bike": float("inf"), "run": 3}}}, "bike"),  # infinite
    ({"race_carryover_z": {"ironman_70_3": {"swim": {"row": 0.1}}}}, "row"),                      # sport the event lacks
    ({"race_carryover_z": {"ironman_70_3": {"row": {"run": 0.1}}}}, "row"),
    ({"reference_weekly_hours": {"ironman_70_3": 5}}, "ironman_70_3"),                            # entry not a mapping
    ({"race_carryover_z": {"ironman_70_3": {"swim": None}}}, "swim"),                             # row not a mapping
    ({"race_carryover_z": [1, 2]}, "race_carryover_z"),                                           # table not a mapping
    ({"reference_weekly_hours": {"ironman_70_3": {"swim": 2, "bike": 5, "run": 3, "row": 1}}}, "row"),  # extra sport
])
def test_unusable_configuration_is_a_config_error(overrides, fragment):
    with pytest.raises(ConfigError) as e:
        compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=1, run=1), physio_config(**overrides))
    assert fragment in str(e.value)


def test_row_that_is_not_a_mapping_is_not_reported_as_a_foreign_sport():
    with pytest.raises(ConfigError, match="must be a mapping"):
        compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=1, run=1),
                          physio_config(race_carryover_z={"ironman_70_3": {"swim": None}}))


@pytest.mark.parametrize("fitness", [(0.1, 0.1), (0.1, 0.1, 0.1, 0.1)])
def test_penalty_rejects_a_fitness_of_the_wrong_length(fitness):
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=1, run=1), physio_config())
    with pytest.raises(ValueError, match=f"{len(fitness)}.*3"):
        r.carryover_penalty(fitness)


def test_negative_fitness_gives_exactly_the_configured_carryover():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=1, run=1), physio_config())
    assert r.carryover_penalty((-5.0, -5.0, 0.0)) == (0.0, 0.1, 0.6)
