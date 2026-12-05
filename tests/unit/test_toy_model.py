from optimiser.model.toy import ToyEps
from toy_fixtures import DAY, HARD, MODEL, REST

def test_step_applies_decay_then_workout():
    r = MODEL.step((5, 4), DAY, HARD)
    assert (r.feasible, r.next_state, r.cost) == (True, (7, 8), 8)

def test_step_feasible_exactly_at_cap():
    assert MODEL.step((5, 6), DAY, HARD).feasible          # 4 + 6 == 10

def test_step_infeasible_above_cap():
    r = MODEL.step((5, 7), DAY, HARD)                       # 5 + 6 > 10
    assert (r.feasible, r.next_state) == (False, None)

def test_rest_decays_and_clamps_at_zero():
    r = MODEL.step((5, 1), DAY, REST)
    assert (r.next_state, r.cost) == ((4, 0), 0)

def test_fitness_is_capped():
    assert MODEL.step((19, 0), DAY, HARD).next_state == (20, 6)

def test_overnight_and_race_performance():
    assert MODEL.overnight((7, 8)) == (6, 6)
    assert MODEL.race_performance((7, 8), None, None) == 1000 - 70 + 16

def test_dominates_is_reflexive_and_directional():
    assert MODEL.dominates((5, 2), (5, 2))
    assert MODEL.dominates((5, 2), (4, 3))
    assert not MODEL.dominates((4, 3), (5, 2))
    assert not MODEL.dominates((5, 3), (4, 2))             # fitter but more tired

def test_box_key_floors_and_clamps():
    eps = ToyEps(fitness=2.0, fatigue=3.0)
    assert MODEL.box_key((7.0, 8.0), eps) == (3, 2)
    assert MODEL.box_key((25.0, 0.0), eps) == (10, 0)      # fitness clamped to cap 20

def test_initial_state():
    assert MODEL.initial_state(None, None) == (0, 0)

def test_chronic_weekly_minutes_rise_with_fitness_only():
    assert MODEL.chronic_weekly_minutes((0, 5)) == 0
    assert MODEL.chronic_weekly_minutes((4, 0)) == MODEL.chronic_weekly_minutes((4, 9)) == 60
    assert MODEL.chronic_weekly_minutes((5, 0)) > MODEL.chronic_weekly_minutes((4, 0))
