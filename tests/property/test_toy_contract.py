from datetime import date
from hypothesis import given, strategies as st
from contract import check_markov, check_monotone, check_non_negative_cost, check_reflexive
from strategies import dominating_toy_pairs, toy_models, toy_workouts
from optimiser.model.toy import ToyEps

DAY = date(2026, 1, 5)

@given(st.data())
def test_toy_model_satisfies_p1_p2_p3(data):
    model = data.draw(toy_models())
    a, b = data.draw(dominating_toy_pairs(model))
    check_reflexive(model, a)
    check_reflexive(model, b)
    for w in data.draw(toy_workouts(max_k=4)):
        check_markov(model, b, DAY, w)
        check_non_negative_cost(model, b, DAY, w)
        check_monotone(model, a, b, DAY, w)

@given(st.data())
def test_toy_box_keys_stay_in_a_range_fixed_by_parameters(data):      # P4
    model = data.draw(toy_models())
    eps = ToyEps(data.draw(st.sampled_from([0.5, 1.0, 2.5])), data.draw(st.sampled_from([0.5, 1.0, 2.5])))
    state = (data.draw(st.floats(0, 1e6)), data.draw(st.floats(0, 1e6)))   # far beyond any block length
    kf, kt = model.box_key(state, eps)
    assert 0 <= kf <= model.fitness_cap // eps.fitness
    assert 0 <= kt <= model.fatigue_cap // eps.fatigue
