"""Model-agnostic checks of the AthleteModel contract (spec 6.1). Each raises AssertionError."""


def check_markov(model, state, day, workout) -> None:
    """P1: step depends only on its arguments."""
    first = model.step(state, day, workout)
    model.step(model.overnight(state), day, workout)    # interleave a call on a different state
    second = model.step(state, day, workout)
    assert first == second, f"step not a pure function of its arguments: {first} != {second}"


def check_non_negative_cost(model, state, day, workout) -> None:
    """P2: cost is never negative."""
    r = model.step(state, day, workout)
    assert r.cost >= 0, f"negative cost {r.cost}"


def check_monotone(model, a, b, day, workout, event=None, stratum=None) -> None:
    """P3, given dominates(a, b)."""
    assert model.dominates(a, b), "precondition: a must dominate b"
    ra = model.step(a, day, workout)
    rb = model.step(b, day, workout)
    if rb.feasible:
        assert ra.feasible, f"b feasible but dominating a infeasible: a={a} b={b}"
    if ra.feasible and rb.feasible:
        assert model.dominates(ra.next_state, rb.next_state), (
            f"next states not dominating: {ra.next_state} vs {rb.next_state}")
        assert ra.cost <= rb.cost, f"cost(a)={ra.cost} > cost(b)={rb.cost}"
    assert model.race_performance(a, event, stratum) <= model.race_performance(b, event, stratum), \
        "race_performance(a) slower than race_performance(b)"
    assert model.dominates(model.overnight(a), model.overnight(b)), "overnight breaks dominance"


def check_reflexive(model, state) -> None:
    """dominates is reflexive (contract point (b) on AthleteModel)."""
    assert model.dominates(state, state), f"dominates(state, state) is False for {state}"
