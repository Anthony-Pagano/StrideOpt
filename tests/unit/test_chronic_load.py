"""Chronic load and the acute:chronic ratio limit (training-load rules design, rule 2; decisions TL-1 to TL-5)."""
import math
from datetime import date

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import ConfigError
from optimiser.model.physio_v1 import PhysioModelV1
from physio_fixtures import PINNED, marathon_model, physio_config, physio_inputs, reported_model, tri_model

DAY = date(2027, 1, 4)
CAT = load_catalogue()
RECENT_RATE = PINNED["recent_training"]["stimulus_per_hour"]
AT_RECENT_RATE = {"chronic_stimulus_per_hour": {s: RECENT_RATE for s in ("swim", "bike", "run")}}
NO_LIMIT = {"acwr_max": 1e9}
ZERO_HOURS = {"recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0}}


def zero_hours_model(**config):
    return PhysioModelV1(physio_inputs(**ZERO_HOURS), physio_config(**config))


def marathon(**config):
    return PhysioModelV1(physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000),
                         physio_config(**config))


# ---- chronic weekly minutes ----------------------------------------------------------------

@pytest.mark.parametrize("build, minutes", [
    (lambda: tri_model(**AT_RECENT_RATE), (1.5 + 4 + 2.5) * 60),
    (lambda: marathon(**AT_RECENT_RATE), 2.5 * 60),                   # only the event's sports count
    (lambda: PhysioModelV1(physio_inputs(recent_weekly_hours={"swim": 1, "bike": 0, "run": 0}),
                           physio_config(**AT_RECENT_RATE)), 60),
    (lambda: zero_hours_model(**AT_RECENT_RATE), 0),
])
def test_chronic_minutes_of_the_recent_steady_state_are_the_recent_hours(build, minutes):
    # self-consistency: at the recent-training rate the conversion undoes the initial state. The steady state is found
    # by bisection to 1e-12 in z, so the round trip holds to a relative 1e-9.
    m = build()
    assert m.chronic_weekly_minutes(m.initial_state()) == pytest.approx(minutes, rel=1e-9, abs=1e-9)


def test_chronic_minutes_at_the_catalogue_rates():
    # 1.5 / 4 / 2.5 h at 50 an hour, back at 72 / 49 / 52 an hour: 1.5·50/72 + 4·50/49 + 2.5·50/52 hours
    m = tri_model()
    expected = (1.5 * 50 / 72 + 4 * 50 / 49 + 2.5 * 50 / 52) * 60
    assert m.chronic_weekly_minutes(m.initial_state()) == pytest.approx(expected, rel=1e-9)


def test_a_sport_below_what_transfer_gives_it_adds_no_minutes():
    # bike fitness 0 or 0.01 with run fitness 1: running alone sustains more bike fitness than that through transfer, so
    # the bike's own stimulus is 0 and the run sustains its fitness alone. Clamping the bike at 0 without re-solving the
    # run would make the minutes fall as bike fitness rose (TL-2).
    m = tri_model()
    run_only = m.chronic_weekly_minutes((0.0, 0.0, 1.0, 0.0, 0.0, 0.0))
    assert m.chronic_weekly_minutes((0.0, 0.01, 1.0, 0.0, 0.0, 0.0)) == run_only
    lam = math.exp(-1 / 42)
    effective_run = 1.0 * (1 - lam) / (0.0012 * math.exp(-1.0 / 0.6))
    assert run_only == pytest.approx(effective_run * 7 * 60 / 52, rel=1e-12)


FAMILIES = {
    "exponential": lambda: tri_model(),
    "power": lambda: tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "power"}),
    "logistic": lambda: tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "logistic"}),
    "marathon": marathon_model,
}
BUILT = {}


def family(name):
    if name not in BUILT:
        BUILT[name] = FAMILIES[name]()
    return BUILT[name]


@st.composite
def fitness_pairs(draw, n):
    """(a, b) with a ≥ b in every sport; b sometimes has bike far below run, where the inversion clamps."""
    b = [draw(st.floats(0, 3)) for _ in range(n)]
    if n == 3 and draw(st.booleans()):
        b[1] = draw(st.floats(0, 0.05))
    a = [f + draw(st.one_of(st.just(0.0), st.floats(1e-6, 1.0))) for f in b]
    return tuple(a), tuple(b)


@pytest.mark.parametrize("name", list(FAMILIES))
@settings(max_examples=300, deadline=None)
@given(data=st.data())
def test_chronic_minutes_and_steady_fatigue_never_fall_as_fitness_rises(name, data):
    m = family(name)
    a, b = data.draw(fitness_pairs(len(m.sports)))
    assert m.chronic.weekly_minutes(a) >= m.chronic.weekly_minutes(b)
    for x, y in zip(m.chronic.steady_fatigue(a), m.chronic.steady_fatigue(b)):
        assert x >= y


@pytest.mark.parametrize("name", list(FAMILIES))
@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_array_versions_equal_the_scalar_ones_to_the_last_places(name, data):
    # both go through exp or powers, where NumPy may differ from math in the last place on some CPUs
    # (GitHub's AVX-512 runners do; decision M4-4), so equal to 1e-12 relative, not bit for bit
    m = family(name)
    n, width = len(m.sports), len(m.sports) + len(m.components)
    rows = data.draw(st.integers(0, 10))
    states = np.array([[data.draw(st.floats(0, 3)) for _ in range(n)] + [0.0] * (width - n) for _ in range(rows)],
                      dtype=np.float64).reshape(rows, width)
    scalar = [tuple(r) for r in states.tolist()]
    close = dict(rel=1e-12, abs=1e-12)
    assert m.chronic_weekly_minutes_batch(states).tolist() == pytest.approx([m.chronic_weekly_minutes(s) for s in scalar],
                                                                            **close)
    columns = m.chronic.steady_fatigue_batch(states[:, :n])
    for i, s in enumerate(scalar):
        assert [c[i] for c in columns] == pytest.approx(list(m.chronic.steady_fatigue(s[:n])), **close)



def test_a_gain_that_underflows_keeps_the_chronic_load_non_decreasing():
    # at fitness 1000 the exponential gain exp(-1000 / 0.6) is 0: without the cap on the effective stimulus both coupled
    # sports would be infinite, the solve would give NaN and the denominator would fall back to the floor
    m = tri_model()
    huge, fit = (1000.0, 1000.0, 1000.0), (1.0, 1.0, 1.0)
    assert m.chronic.weekly_minutes(huge) >= m.chronic.weekly_minutes(fit)
    steady_huge, steady_fit = m.chronic.steady_fatigue(huge), m.chronic.steady_fatigue(fit)
    assert all(not math.isnan(x) and x >= y for x, y in zip(steady_huge, steady_fit))
    rows = np.array([huge + (0.0,) * 3, fit + (0.0,) * 3])
    close = dict(rel=1e-12, abs=1e-12)          # exp may differ from math's in the last place (decision M4-4)
    assert m.chronic_weekly_minutes_batch(rows).tolist() == pytest.approx(
        [m.chronic.weekly_minutes(huge), m.chronic.weekly_minutes(fit)], **close)
    columns = m.chronic.steady_fatigue_batch(rows[:, :3])
    for i, steady in enumerate((steady_huge, steady_fit)):
        assert [c[i] for c in columns] == pytest.approx(list(steady), **close)

def test_chronic_minutes_batch_checks_its_input():
    with pytest.raises(ValueError):
        tri_model().chronic_weekly_minutes_batch(np.zeros((2, 5)))


# ---- the steady-state fatigue the ratio divides by --------------------------------------------

@pytest.mark.parametrize("build", [marathon_model, reported_model])
def test_steady_fatigue_of_the_recent_steady_state_is_the_initial_fatigue(build):
    # no transfer between the sports trained, so the relief taken before the transfer solve is exact (TL-3)
    m = build()
    n = len(m.sports)
    assert m.chronic.steady_fatigue(m.initial_state()[:n]) == pytest.approx(m.initial_state()[n:], rel=1e-9)


def test_steady_fatigue_of_the_example_triathlete_is_within_a_quarter_percent_of_its_initial_fatigue():
    # bike and run exchange transfer, so relieving each sport's effective stimulus by its own fitness before the solve
    # differs a little from relieving each sport's own stimulus (TL-3): the ratio starts at 0.9988 / 0.9980 / 0.9996
    m = tri_model()
    steady = m.chronic.steady_fatigue(m.initial_state()[:3])
    assert steady == pytest.approx(m.initial_state()[3:], rel=2.5e-3)
    assert all(s >= x for s, x in zip(steady, m.initial_state()[3:]))


# ---- the ratio limit in step ------------------------------------------------------------------

def test_the_ratio_limit_blocks_a_session_the_fatigue_caps_allow():
    # a 0-hour athlete: the denominator is the floor (240 overall). Overall fatigue 400 decays to 346.8 overnight, and a
    # 60-min easy ride adds 36: 382.8 / 240 = 1.59 > 1.5, far below the 900 cap.
    m, unlimited = zero_hours_model(), zero_hours_model(**NO_LIMIT)
    state = (0.0, 0.0, 0.0, 400.0, 0.0, 0.0)
    ride = CAT.by_id("bike_easy_60")
    assert not m.step(state, DAY, ride).feasible
    assert unlimited.step(state, DAY, ride).feasible
    assert m.step(state, DAY, CAT.by_id("rest")).feasible          # rest is always feasible
    assert m.step((0.0, 0.0, 0.0, 300.0, 0.0, 0.0), DAY, ride).feasible     # 296.1 / 240 = 1.23


def test_a_fitter_athlete_may_carry_more_fatigue():
    # the same fatigue as above with the example athlete's fitness: its chronic load is above the floor
    m = tri_model()
    fit = m.initial_state()[:3]
    steady = m.chronic.steady_fatigue(fit)
    assert steady[0] > PINNED["acwr_floor"]["overall"]
    assert m.step(fit + (400.0, 0.0, 0.0), DAY, CAT.by_id("bike_easy_60")).feasible


def test_the_floor_keeps_every_first_session_of_a_0_hour_athlete():
    # every session the 0-hour athlete's tolerance and the caps allow from rest stays feasible under the ratio limit
    m, unlimited = zero_hours_model(), zero_hours_model(**NO_LIMIT)
    start = m.initial_state()
    assert start == (0.0,) * 6
    allowed = [w for w in physio_inputs(**ZERO_HOURS).workouts if unlimited.step(start, DAY, w).feasible]
    assert len(allowed) > 10
    assert [w.id for w in allowed if not m.step(start, DAY, w).feasible] == []


def test_the_soft_cost_above_1_3():
    # a 0-hour athlete, so each ratio is the fatigue after the day over the floor; rest pays it too (the fatigue is
    # experienced): a ride from 340 / 240 ends at 1.38 / 1.29, a rest day from 380 at 1.37 overall
    weight = PINNED["acwr_cost_weight"]
    m, without = zero_hours_model(), zero_hours_model(acwr_cost_weight=0.0)
    for state, w in (((0.0, 0.0, 0.0, 340.0, 240.0, 0.0), CAT.by_id("bike_easy_60")),
                     ((0.0, 0.0, 0.0, 380.0, 0.0, 0.0), CAT.by_id("rest"))):
        r, base = m.step(state, DAY, w), without.step(state, DAY, w)
        assert r.next_state == base.next_state
        floors = PINNED["acwr_floor"]
        ratios = [x / floors[c] for x, c in zip(r.next_state[3:], ("overall", "legs", "upper"))]
        excess = sum(max(0.0, q - 1.3) ** 2 for q in ratios)
        assert excess > 0
        assert r.cost == pytest.approx(base.cost + weight * excess, rel=1e-12)


def test_no_soft_cost_below_1_3():
    m, without = tri_model(), tri_model(acwr_cost_weight=0.0)
    for w in ("rest", "bike_easy_60", "run_easy_45"):
        assert m.step(m.initial_state(), DAY, CAT.by_id(w)) == without.step(m.initial_state(), DAY, CAT.by_id(w))


def test_step_batch_decides_the_ratio_like_step():
    m = zero_hours_model()
    # overall 373.0 ends a ride at 359.4 / 240 = 1.497, 374.5 at 360.6 / 240 = 1.503
    states = np.array([[0.0, 0.0, 0.0, x, y, 0.0] for x in (150.0, 300.0, 373.0, 374.5, 400.0)
                       for y in (0.0, 200.0, 230.0)])
    for wid in ("bike_easy_60", "run_easy_45", "rest", "brick_90"):
        w = CAT.by_id(wid)
        feasible, nxt, costs = m.step_batch(states, w)
        scalar = [m.step(tuple(r), DAY, w) for r in states.tolist()]
        assert feasible.tolist() == [r.feasible for r in scalar]
        assert 0 < sum(feasible) < len(states) or wid == "rest"
        assert costs.tolist() == pytest.approx([r.cost for r in scalar if r.feasible], rel=1e-12)


# ---- configuration ------------------------------------------------------------------------------

@pytest.mark.parametrize("name, value", [
    ("acwr_max", 0),
    ("acwr_soft", -0.1),
    ("acwr_cost_weight", -1.0),
    ("acwr_floor", PINNED["acwr_floor"] | {"legs": 0}),
    ("chronic_stimulus_per_hour", PINNED["chronic_stimulus_per_hour"] | {"bike": 0}),
])
def test_ratio_parameters_that_would_break_the_contract_are_refused(name, value):
    with pytest.raises(ConfigError, match=name):
        tri_model(**{name: value})


@pytest.mark.parametrize("transfer, match", [
    # swim also trains the bike: bike exchanges transfer with swim and run
    (PINNED["transfer"] | {"swim": {"swim": 1.0, "bike": 0.1, "run": 0.0}}, "at most two sports"),
    # running carries over to the bike more than one for one: bike fatigue falls as run fitness rises
    (PINNED["transfer"] | {"run": {"swim": 0.0, "bike": 2.0, "run": 1.0}}, "not be monotone|above"),
    (PINNED["transfer"] | {"run": {"swim": 0.0, "bike": 0.15, "run": 0.0}}, r"transfer\[run\]\[run\]"),
])
def test_transfer_the_chronic_load_cannot_invert_monotonically_is_refused(transfer, match):
    with pytest.raises(ConfigError, match=match):
        tri_model(transfer=transfer)


def test_transfer_outside_the_event_is_not_checked():
    marathon(transfer=PINNED["transfer"] | {"swim": {"swim": 1.0, "bike": 0.1, "run": 0.1}})
