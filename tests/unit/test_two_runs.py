import dataclasses
import time
from datetime import date

import pytest
import optimiser.search.two_runs as two_runs
from optimiser.model.batch import EpsTooFine
from optimiser.search.batch import solve_batch
from optimiser.search.problem import NoFeasibleSchedule, SearchProblem
from optimiser.search.two_runs import solve_eps_two_runs
from physio_fixtures import marathon_model, physio_inputs, tri_model

INPUTS = physio_inputs()
MODEL = tri_model()
WORKOUTS = INPUTS.workouts[:6]
EPS = MODEL.default_eps(4.0)


def problem(goal=0.0, days=8, ceiling=600, workouts=WORKOUTS):
    return SearchProblem(model=MODEL, workouts=workouts, start_date=date(2027, 1, 4), num_days=days,
                         ceiling_minutes=ceiling, goal_seconds=goal, initial_state=MODEL.initial_state())


def key(r):
    return (r.schedule, r.total_cost, r.predicted_seconds, r.qualified)


def both(p):
    return solve_batch(p, EPS), solve_batch(p, EPS, keep="fittest")


def test_goal_reached_by_todays_search_runs_once():
    cheap = solve_batch(problem(), EPS)
    p = problem(cheap.predicted_seconds + 1000)
    r = solve_eps_two_runs(p, EPS)
    assert (r.meta.runs, r.meta.keep, r.meta.second_run_cut) == (1, "cheapest", False)
    assert key(r) == key(solve_batch(p, EPS))


def test_goal_met_exactly_counts_as_reached():
    cheap = solve_batch(problem(), EPS)
    r = solve_eps_two_runs(problem(cheap.predicted_seconds), EPS)
    assert r.meta.runs == 1 and r.qualified


def test_goal_missed_runs_both_and_picks_by_the_final_rule():
    p = problem(0.0)
    cheap, fit = both(p)
    r = solve_eps_two_runs(p, EPS)
    assert r.meta.runs == 2 and not r.qualified
    want = fit if fit.predicted_seconds < cheap.predicted_seconds else cheap
    assert key(r) == key(want)
    assert r.meta.max_labels == max(cheap.meta.max_labels, fit.meta.max_labels)


def test_the_fittest_plan_wins_when_only_it_reaches_the_goal():
    for days in range(4, 13):
        p = problem(0.0, days=days)
        cheap, fit = both(p)
        if fit.predicted_seconds < cheap.predicted_seconds:
            break
    assert fit.predicted_seconds < cheap.predicted_seconds, "precondition: the fittest run is faster"
    goal = (fit.predicted_seconds + cheap.predicted_seconds) / 2
    r = solve_eps_two_runs(dataclasses.replace(p, goal_seconds=goal), EPS)
    assert r.qualified and r.meta.keep == "fittest" and r.meta.runs == 2
    assert r.predicted_seconds <= goal
    assert key(r) == key(solve_batch(dataclasses.replace(p, goal_seconds=goal), EPS, keep="fittest"))


@pytest.mark.parametrize("goal", [1e9, 0.0])
def test_progress_only_rises_and_ends_at_its_total(goal):
    seen = []
    solve_eps_two_runs(problem(goal), EPS, lambda d, t: seen.append((d, t)))
    assert {t for _, t in seen} == {16}
    assert [d for d, _ in seen] == sorted(d for d, _ in seen)
    assert seen[-1] == (16, 16)
    assert seen.count((16, 16)) == 1


def test_a_cut_second_run_returns_todays_plan(monkeypatch):
    p = problem(0.0)
    fittest_calls = []
    real = two_runs.solve_batch
    def spy(problem, eps, progress=None, keep="cheapest"):
        if keep == "fittest":
            fittest_calls.append(1)
        return real(problem, eps, progress, keep=keep)
    monkeypatch.setattr(two_runs, "solve_batch", spy)
    seen = []
    r = solve_eps_two_runs(p, EPS, lambda d, t: seen.append(d), deadline=time.monotonic() - 1)
    assert (r.meta.runs, r.meta.second_run_cut) == (2, True)
    assert key(r) == key(solve_batch(p, EPS))
    assert max(seen) <= 8                       # only the first run reported


def test_a_deadline_passing_during_the_second_run_cuts_it_before_it_reports(monkeypatch):
    p = problem(0.0)
    clock, seen, real = [0.0], [], two_runs.solve_batch
    monkeypatch.setattr(two_runs.time, "monotonic", lambda: clock[0])
    def spy(problem, eps, progress=None, keep="cheapest"):
        if keep == "cheapest":
            return real(problem, eps, progress, keep=keep)
        def late(d, t):
            clock[0] = 20.0                     # the deadline (10) passes while the second run works
            progress(d, t)
        return real(problem, eps, late, keep=keep)
    monkeypatch.setattr(two_runs, "solve_batch", spy)
    r = solve_eps_two_runs(p, EPS, lambda d, t: seen.append(d), deadline=10.0)
    assert (r.meta.runs, r.meta.second_run_cut) == (2, True)
    assert key(r) == key(solve_batch(p, EPS)) and max(seen) <= 8


def test_a_state_dependent_refusal_of_the_first_run_tries_the_fittest(monkeypatch):
    p = problem(0.0)
    real = two_runs.solve_batch
    def refuse_cheapest(problem, eps, progress=None, keep="cheapest"):
        if keep == "cheapest":
            raise NoFeasibleSchedule("merged away", "minimum", False)
        return real(problem, eps, progress, keep=keep)
    monkeypatch.setattr(two_runs, "solve_batch", refuse_cheapest)
    r = solve_eps_two_runs(p, EPS)
    assert key(r) == key(solve_batch(p, EPS, keep="fittest")) and r.meta.runs == 2

    def refuse_all(problem, eps, progress=None, keep="cheapest"):
        raise NoFeasibleSchedule(f"nothing for {keep}", "minimum", False)
    monkeypatch.setattr(two_runs, "solve_batch", refuse_all)
    with pytest.raises(NoFeasibleSchedule, match="nothing for cheapest"):
        solve_eps_two_runs(p, EPS)


def test_a_state_free_refusal_is_raised_without_a_second_run():
    p = problem(0.0, ceiling=0, days=7)        # a full week where the ceiling forbids every session
    with pytest.raises(NoFeasibleSchedule) as raised:
        solve_eps_two_runs(p, EPS)
    assert raised.value.state_free


def test_a_state_free_refusal_does_not_call_the_fittest_run(monkeypatch):
    calls = []
    def refuse(problem, eps, progress=None, keep="cheapest"):
        calls.append(keep)
        raise NoFeasibleSchedule("fixed", "session_cap", False, state_free=True)
    monkeypatch.setattr(two_runs, "solve_batch", refuse)
    with pytest.raises(NoFeasibleSchedule):
        solve_eps_two_runs(problem(0.0), EPS)
    assert calls == ["cheapest"]


def test_reference_fallback_on_eps_too_fine(monkeypatch):
    p = problem(0.0)
    keeps = []
    real = two_runs.solve
    def too_fine(*args, **kwargs):
        raise EpsTooFine("too fine")
    def reference(problem, mode, eps=None, progress=None, keep="cheapest"):
        keeps.append(keep)
        return real(problem, mode, eps, progress, keep=keep)
    monkeypatch.setattr(two_runs, "solve_batch", too_fine)
    monkeypatch.setattr(two_runs, "solve", reference)
    r = solve_eps_two_runs(p, EPS)
    assert keeps == ["cheapest", "fittest"] and r.meta.runs == 2


def test_a_refused_second_run_after_the_deadline_returns_todays_plan(monkeypatch):
    p = problem(0.0)
    clock, real = [0.0], two_runs.solve_batch
    monkeypatch.setattr(two_runs.time, "monotonic", lambda: clock[0])
    def spy(problem, eps, progress=None, keep="cheapest"):
        if keep == "cheapest":
            return real(problem, eps, progress, keep=keep)
        clock[0] = 20.0                         # the deadline (10) passes, then the fittest run is refused
        raise NoFeasibleSchedule("nothing fitter", "minimum", False)
    monkeypatch.setattr(two_runs, "solve_batch", spy)
    def callback(done, total):
        if clock[0] > 10.0:
            raise TimeoutError("the caller's deadline")
    r = solve_eps_two_runs(p, EPS, callback, deadline=10.0)
    assert (r.meta.runs, r.meta.second_run_cut) == (2, True)
    assert key(r) == key(solve_batch(p, EPS))


def test_a_finished_first_plan_survives_the_callback_raising_past_the_deadline(monkeypatch):
    p = problem(1e9)                            # the first run reaches the goal
    clock = [0.0]
    monkeypatch.setattr(two_runs.time, "monotonic", lambda: clock[0])
    real = two_runs.solve_batch
    def spy(problem, eps, progress=None, keep="cheapest"):
        result = real(problem, eps, progress, keep=keep)
        clock[0] = 20.0                         # the deadline (10) passes while the last layer is scored
        return result
    monkeypatch.setattr(two_runs, "solve_batch", spy)
    def callback(d, t):
        if clock[0] > 10.0:
            raise RuntimeError("deadline")
    r = solve_eps_two_runs(p, EPS, callback, deadline=10.0)
    assert r.meta.runs == 1 and key(r) == key(solve_batch(p, EPS))


def test_an_error_of_the_callback_before_the_deadline_still_propagates_after_a_first_plan(monkeypatch):
    def callback(d, t):
        if (d, t) == (16, 16):
            raise RuntimeError("boom")
    with pytest.raises(RuntimeError, match="boom"):
        solve_eps_two_runs(problem(1e9), EPS, callback, deadline=time.monotonic() + 1000)


def test_the_only_plan_is_not_cut_when_the_first_run_was_refused(monkeypatch):
    p = problem(0.0)
    real = two_runs.solve_batch
    def refuse_cheapest(problem, eps, progress=None, keep="cheapest"):
        if keep == "cheapest":
            raise NoFeasibleSchedule("merged away", "minimum", False)
        return real(problem, eps, progress, keep=keep)
    monkeypatch.setattr(two_runs, "solve_batch", refuse_cheapest)
    # a deadline already passed: with no first plan to fall back on, the fittest run still completes
    r = solve_eps_two_runs(p, EPS, lambda d, t: None, deadline=time.monotonic() - 1)
    assert r.meta.runs == 2 and not r.meta.second_run_cut
    assert key(r) == key(solve_batch(p, EPS, keep="fittest"))
    # the caller's own deadline handling applies: its error propagates unchanged
    class Timeout(Exception):
        pass
    def callback(d, t):
        raise Timeout
    with pytest.raises(Timeout):
        solve_eps_two_runs(p, EPS, callback, deadline=time.monotonic() - 1)
