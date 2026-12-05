from hypothesis import given, strategies as st
from optimiser.model.toy import ToyEps
from optimiser.search.labels import Candidate, prune_eps, prune_exact
from toy_fixtures import MODEL

def c(fit, fat, cost, week=0, parent=0, code=0):
    return Candidate((fit, fat), week, cost, parent, code)

def test_exact_drops_dominated_and_costlier():
    a, b = c(5, 2, 3), c(4, 3, 4)
    assert prune_exact([b, a], MODEL) == [a]

def test_exact_keeps_dominated_but_cheaper():
    a, b = c(5, 2, 3), c(4, 3, 2)
    assert prune_exact([a, b], MODEL) == [a, b]

def test_exact_keeps_incomparable_states():
    a, b = c(5, 3, 1), c(4, 2, 1)
    assert prune_exact([a, b], MODEL) == [a, b]

def test_exact_never_compares_across_week_counters():
    a, b = c(5, 2, 3, week=0), c(4, 3, 4, week=2)
    assert prune_exact([a, b], MODEL) == [a, b]

def test_exact_keeps_exactly_one_of_identical_labels():
    a, b = c(5, 2, 3, parent=0), c(5, 2, 3, parent=1)
    assert prune_exact([a, b], MODEL) == [a]

def test_eps_keeps_cheapest_per_box_with_exact_values():
    eps = ToyEps(2.0, 2.0)
    a, b, d = c(4.0, 2.0, 5), c(5.5, 3.5, 4), c(6.0, 2.0, 9)      # a, b share box (2, 1); d is box (3, 1)
    assert prune_eps([a, b, d], MODEL, eps) == [b, d]              # b unrounded

def test_eps_tie_keeps_first_and_separates_week_counters():
    eps = ToyEps(2.0, 2.0)
    a, b, d = c(4, 2, 5), c(5, 3, 5), c(4, 2, 7, week=1)
    assert prune_eps([a, b, d], MODEL, eps) == [a, d]


def test_exact_drops_equal_cost_dominated_label_whatever_the_order():
    a, b = c(5, 2, 3), c(4, 3, 3)
    assert prune_exact([a, b], MODEL) == [a]
    assert prune_exact([b, a], MODEL) == [a]


candidate_lists = st.lists(
    st.builds(lambda fit, fat, cost, week: c(fit, fat, cost, week=week),
              st.integers(0, 4), st.integers(0, 4), st.integers(0, 3), st.integers(0, 1)),
    max_size=12)                    # small ranges so ties and duplicates are common

@given(candidate_lists)
def test_exact_pruning_matches_literal_rule(cands):
    cands = [cand._replace(parent=i) for i, cand in enumerate(cands)]   # tell duplicates apart
    # spec §7.3 read literally: drop i iff some other j with the same week_units dominates it at
    # cost <= its own, not as an exact tie, or is an exact tie (mutual dominance, equal cost) with j < i
    def beats(j, i):
        a, b = cands[j], cands[i]
        if a.week_units != b.week_units:
            return False
        j_covers_i = MODEL.dominates(a.state, b.state) and a.cost <= b.cost
        i_covers_j = MODEL.dominates(b.state, a.state) and b.cost <= a.cost
        return (j_covers_i and not i_covers_j) or (j_covers_i and i_covers_j and j < i)
    expected = [cand for i, cand in enumerate(cands)
                if not any(beats(j, i) for j in range(len(cands)) if j != i)]
    assert prune_exact(cands, MODEL) == expected


class ScoreModel:
    """box_key: the state's second value; prune_score: its first."""
    def box_key(self, state, eps):
        return (state[1],)

    def prune_score(self, state):
        return float(state[0])

def test_eps_fittest_keeps_the_lowest_score_per_box():
    a, b, d, e = c(5, 0, 1), c(2, 0, 9), c(3, 0, 2), c(7, 1, 4)
    assert prune_eps([a, b, d, e], ScoreModel(), None, keep="fittest") == [b, e]       # b is not the cheapest

def test_eps_fittest_ties_go_to_the_cheaper_then_the_first():
    a, b, d = c(2, 0, 5), c(2, 0, 3), c(2, 0, 3)
    assert prune_eps([a, b, d], ScoreModel(), None, keep="fittest") == [b]
    assert prune_eps([a, d, b], ScoreModel(), None, keep="fittest") == [d]
