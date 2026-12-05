"""The ε plan's two runs (design, "Order of the runs"): today's search first, and only when its plan
misses the goal the fittest-per-box search, best effort under a deadline, then the final pick."""

from __future__ import annotations

import dataclasses
import time
from collections.abc import Callable

from optimiser.model.batch import EpsTooFine
from optimiser.search.batch import solve_batch
from optimiser.search.dp import solve
from optimiser.search.labels import final_pick
from optimiser.search.problem import Keep, NoFeasibleSchedule, SearchProblem, SearchResult

Progress = Callable[[int, int], None]


class _SecondRunCut(Exception):
    """The second run passed its deadline; internal, never leaves `solve_eps_two_runs`."""


def solve_eps_two_runs(problem: SearchProblem, eps: object, progress: Progress | None = None, *,
                       batch: bool = True, deadline: float | None = None) -> SearchResult:
    """Run the cheapest search; if its plan misses the goal, run the fittest search too and pick by the
    final rule. `deadline` is a `time.monotonic()` value that cuts the second run only (the first run is
    never cut here). Progress counts 2 * D layers: the first run reports (d, 2D), the second (D + d, 2D).
    """
    started = time.perf_counter()
    days = problem.num_days
    total = 2 * days

    def report(done: int) -> None:
        if progress is not None:
            progress(done, total)

    def run(keep: Keep, on_progress: Progress | None) -> SearchResult:
        if batch:
            try:
                return solve_batch(problem, eps, on_progress, keep=keep)
            except EpsTooFine:
                pass                # the reference search keys boxes by tuple and has no such limit
        return solve(problem, "eps", eps, on_progress, keep=keep)

    def finish(chosen: SearchResult, runs: int, cut: bool, finished: list[SearchResult]) -> SearchResult:
        meta = dataclasses.replace(chosen.meta, runs=runs, second_run_cut=cut,
                                   runtime_s=time.perf_counter() - started,
                                   max_labels=max(r.meta.max_labels for r in finished))
        return dataclasses.replace(chosen, meta=meta)

    first: SearchResult | None = None
    first_error: NoFeasibleSchedule | None = None
    try:
        first = run("cheapest", lambda d, _total: report(d))
    except NoFeasibleSchedule as exc:
        if exc.state_free:
            raise
        first_error = exc
    if first is not None and first.qualified:
        try:
            report(total)
        except Exception:
            if deadline is None or time.monotonic() <= deadline:
                raise
            # a finished plan is never failed by the deadline callback firing on the closing report
        return finish(first, 1, False, [first])

    def second_progress(d: int, _total: int) -> None:
        if first is None:                   # the only plan: the caller's own deadline handling applies
            report(days + d)
            return
        if deadline is not None and time.monotonic() > deadline:
            raise _SecondRunCut
        try:
            report(days + d)
        except Exception:
            if deadline is not None and time.monotonic() > deadline:
                raise _SecondRunCut from None      # the caller's own deadline check fired during the forward
            raise

    second: SearchResult | None = None
    try:
        if first is not None and deadline is not None and time.monotonic() > deadline:
            raise _SecondRunCut
        second = run("fittest", second_progress)
    except _SecondRunCut:
        # no final (2D, 2D) report here: it would trigger the caller's deadline callback
        return finish(first, 2, True, [first])
    except NoFeasibleSchedule:
        pass
    if second is None:                      # the fittest run found nothing
        if first is None:
            raise first_error from None
        cut = deadline is not None and time.monotonic() > deadline
        if not cut:
            try:
                report(total)
            except Exception:
                if deadline is None or time.monotonic() <= deadline:
                    raise
                cut = True                  # the caller's deadline check fired on this report
        return finish(first, 2, cut, [first])
    if first is None:
        return finish(second, 2, False, [second])
    rules = problem.rules
    tolerance = rules.pick_tolerance if rules is not None else 0.0
    index, _ = final_pick([first.predicted_seconds, second.predicted_seconds],
                          [first.total_cost, second.total_cost], problem.goal_seconds, tolerance)
    return finish((first, second)[index], 2, False, [first, second])
