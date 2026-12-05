import numpy as np
import pytest
from physio_fixtures import PINNED, marathon_model, tri_model
from toy_fixtures import MODEL as TOY

MODELS = {"triathlon": tri_model(), "marathon": marathon_model()}


def random_states(model, rows=500, seed=7):
    """States inside the box range: fitness from 0 to the range's top, fatigue from 0 to the cap."""
    rng = np.random.default_rng(seed)
    n = len(model.sports)
    cols = [rng.uniform(0.0, hi - floor, rows) for floor, (_, hi) in zip(model.z_floor, model._box_range)]
    cols += [rng.uniform(0.0, PINNED["fatigue_cap"][c], rows) for c in model.components]
    return np.stack(cols, axis=1).reshape(rows, n + len(model.components))


@pytest.mark.parametrize("name", list(MODELS))
def test_scalar_and_array_scores_agree_bit_for_bit(name):
    model = MODELS[name]
    states = random_states(model)
    scores = model.prune_score_batch(states)
    assert scores.shape == (len(states),)
    for got, row in zip(scores.tolist(), states):
        assert got == model.prune_score(tuple(row.tolist()))


@pytest.mark.parametrize("name", list(MODELS))
def test_score_is_the_predicted_finish_if_the_race_were_tomorrow(name):
    model = MODELS[name]
    for row in random_states(model):
        s = tuple(row.tolist())
        assert abs(model.prune_score(s) - model.race_performance(model.overnight(s))) < 0.05


@pytest.mark.parametrize("name", list(MODELS))
def test_score_clamps_outside_the_curve(name):
    model = MODELS[name]
    n = len(model.sports)
    caps = [PINNED["fatigue_cap"][c] for c in model.components]
    far = tuple([50.0] * n + [0.0] * len(caps))
    low = tuple([0.0] * n + caps)
    for s in (far, low):
        score = model.prune_score(s)
        assert np.isfinite(score)
        assert abs(score - model.race_performance(model.overnight(s))) < 0.05
        assert model.prune_score_batch(np.array([s]))[0] == score


def test_toy_score_is_tomorrows_race():
    for s in [(0.0, 0.0), (5.0, 3.0), (20.0, 1.0), (1.0, 40.0)]:
        assert TOY.prune_score(s) == TOY.race_performance(TOY.overnight(s), None, None)
