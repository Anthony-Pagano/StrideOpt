# M4 — Benchmarks and Performance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure the optimiser (run time, memory, speed-up over brute force, the ε-mode gap, and what its plans look like) in a reproducible report, and make a full-length training block practical by processing each search layer as arrays instead of one label at a time.

**Architecture:** The existing search (`search/dp.py`) stays untouched as the reference. A new ε-mode search, `search/batch.py`, runs the same algorithm on NumPy arrays: one layer is a matrix of states, and the model advances every label for a workout in one call. It must reproduce the reference search label for label, and is tested against it. Benchmarks live in a top-level `benchmarks/` package; each measurement runs in a fresh subprocess and the numbers are written to `benchmarks/report.md`.

**Tech Stack:** Python 3.12, uv, NumPy, pydantic v2, SQLAlchemy 2, PyYAML, pytest + hypothesis. No new dependency (no numba, no SciPy).

**Spec:** `docs/spec.md` — this plan implements §13 milestone M4: the five benchmarks of §9, the complexity statements of §8 as measurements, and §3's "optimise hot loops only after profiling". The latency target of §9 (a 16-week 70.3 block in about a minute) is a working target: this plan measures against it and reports the result either way.

## Profile that motivates the design

Measured on the M3 code before this plan (two-week block, example athlete, spec ε sizes): 1.8 million `step` calls; 58 % of the time in `PhysioModelV1.step`, 28 % in `box_key`, the rest in pruning and the search loop. The label count per layer rises through each week (to about 13,000 by day 14) and collapses on Sunday when the weekly counter resets (to a few hundred). The cost is per-label Python work, so the fix is to do that work per layer in NumPy, not to change the algorithm.

## Global Constraints

- Python 3.12. Dependencies stay as they are. No numba, no SciPy, no Cython.
- `engine/optimiser/search/dp.py`, `labels.py`, `brute_force.py` and `problem.py` do not change. `engine/optimiser/model/interface.py` and `toy.py` do not change. The scalar methods of `PhysioModelV1` (`step`, `overnight`, `box_key`, `race_performance`, …) keep their behaviour bit for bit.
- The batch search implements exactly the ε algorithm of spec §7.2–7.5: same transitions, same Sunday rule, same pruning rule (lowest cost per `(week counter, box)`, earliest candidate on a cost tie), same final selection, same backpointer layout (`uint8` workout code, `uint32` parent). It is not a new algorithm and adds no heuristic.
- Batch arithmetic must mirror the scalar arithmetic operation for operation where the result feeds a comparison: sums over sports and components are accumulated exactly as the scalar code accumulates them, with elementwise operations (no `np.dot`, no `np.sum` over an axis). Where the scalar code calls Python 3.12's built-in `sum()` over floats, that is compensated (Neumaier) summation, not a plain left-to-right sum, and the batch code reproduces it elementwise with `_python_sum`. So feasibility decisions and fatigue values are bit-identical to the scalar model. Only `exp` and `**` may differ from the scalar result, by rounding in the last place. (Corrected after the final review: this line first said "left to right".)
- No physiological or modelling constant is hard-coded (spec §0).
- Spec §8: "Do not claim unmeasured speedups." Every number in `benchmarks/report.md` is written by a benchmark run; the report states the machine, the commit and the sizes, and says "timed out" or "not run" where that is the truth.
- Benchmarks are not part of `uv run pytest`. A smoke test runs every benchmark in a quick mode with tiny sizes.
- Same input → same output, every run (run times aside). No random number generator in `engine/`; benchmarks may draw instances only from a fixed, written-down list.
- Commit messages carry no `Co-Authored-By` line and no other attribution trailer.
- Work on branch `m4-benchmarks`, created from `m3-physio-model`.
- Every [PROPOSED] item this plan adds (M4-1 … M4-8, Task 1) must be named in the PR description.

## Review Focus

Input classes the spec implies but does not spell out. Each has a test in the task named.

1. **A layer where every label is infeasible for a workout, or where no label survives at all.** Expected: empty arrays flow through without error; an empty layer raises the same `NoFeasibleSchedule` the reference search raises. → Tasks 2, 3.
2. **A model that has no batch methods** (the ToyModel). Expected: planning and benchmarks fall back to the reference search; nothing crashes. → Tasks 3, 4.
3. **A box index that would overflow** (very fine ε: millions of boxes per dimension). Expected: a clear `ValueError` before the search starts, not a silent wrap-around that merges unrelated labels. → Task 2.
4. **A benchmark that runs out of time.** Expected: the report records "timed out after N s" for that row and the run continues. → Task 5.
5. **Batch and reference search disagreeing.** Expected: never; any difference in schedule, label counts or totals fails a property test. → Task 3.

---

## File Structure

```
engine/optimiser/model/batch.py              BatchModel protocol
engine/optimiser/model/physio_v1.py          (modify) step_batch, box_index_batch, box_count
engine/optimiser/search/batch.py             solve_batch (ε mode on arrays)
engine/optimiser/planning/plan.py            (modify) use the batch search; relative replay tolerance
docs/decisions.md                            (modify) M4 section
benchmarks/__init__.py
benchmarks/harness.py                        run a measurement in a subprocess; time, peak memory, linear fit
benchmarks/worker.py                         the subprocess entry point
benchmarks/problems.py                       the fixed benchmark instances (toy and physio)
benchmarks/scaling.py                        benchmarks 1 and 2
benchmarks/speedup.py                        benchmark 3
benchmarks/eps_gap.py                        benchmark 4
benchmarks/diagnostics.py                    benchmark 5
benchmarks/report.py                         run everything, write report.md
benchmarks/report.md                         generated, checked in
tests/unit/test_physio_batch.py
tests/property/test_batch_search.py
tests/unit/test_plan.py                      (modify)
tests/integration/test_cli_plan.py           (modify) pin the --out check
tests/unit/test_bench_harness.py
tests/integration/test_benchmarks.py         quick-mode smoke test
```

---

### Task 1: Housekeeping and decision log

**Files:**
- Modify: `tests/integration/test_cli_plan.py`, `docs/decisions.md`

- [ ] **Step 1: Create the branch** — `git switch -c m4-benchmarks m3-physio-model`.

- [ ] **Step 2: Pin the `--out` check.** `test_out_in_a_missing_directory_is_refused_before_the_search` passes whether the directory check runs before or after the search. Add the `monkeypatch` fixture to it and, before the `run(...)` call, add:

```python
    monkeypatch.setattr("cli.plan_command.load_profile",
                        lambda *a, **k: pytest.fail("--out was not checked before loading the profile"))
```

- [ ] **Step 3: Show the pin works.** Temporarily move the `--out` parent-directory check in `cli/plan_command.py` to after the profile is loaded, run `uv run pytest tests/integration/test_cli_plan.py -q -k missing_directory` — Expected: FAIL. Revert; confirm `git diff -- cli` is empty.

- [ ] **Step 4: Append to `docs/decisions.md`** this section, verbatim:

```markdown
## M4 implementation details [PROPOSED — flag in the PR]

| # | Detail | Why |
|---|---|---|
| M4-1 | A second ε-mode search, `search/batch.py`, processes each layer as NumPy arrays. It is the same algorithm as `search/dp.py` (spec §7.2–7.5), which stays unchanged as the reference. | Profiling showed the time goes to per-label Python work (58 % in the model step, 28 % in box keys), not to the algorithm. |
| M4-2 | The batch search must reproduce the reference search exactly: the same surviving labels in every layer and the same schedule. Property tests compare the two. | An optimisation that changes answers is a different optimiser. |
| M4-3 | Models opt in to the batch search by providing `step_batch`, `box_index_batch` and `box_count`. `PhysioModelV1` does; `ToyModel` does not and keeps using the reference search. | Keeps the six-method interface of spec §6.1 as the contract; the batch methods are an accelerator, not a requirement. |
| M4-4 | Batch arithmetic accumulates sums in the same order as the scalar model, so feasibility and fatigue are bit-identical; only `exp` and powers may differ in the last place. | Makes M4-2 achievable: a label can only land in a different box if a value sits within rounding of a box edge. |
| M4-5 | Exact mode is not accelerated. | It is only usable on tiny problems (M3-13) and is the verification path. |
| M4-6 | Planning uses the batch search for ε mode whenever the model supports it. The replay check now uses a relative tolerance (1e-9) as well as the absolute one. | Batch and scalar totals can differ in the last place; the check must still catch a real disagreement. |
| M4-7 | Benchmarks run each measurement in a fresh subprocess and record wall time and peak resident memory; a run that exceeds its time limit is reported as timed out. The report is generated, never hand-edited. | Spec §8: no unmeasured claims. Fresh processes keep peak-memory numbers independent. |
| M4-8 | Benchmarks 1–3 (scaling and speed-up) are measured on both models where it makes sense: the ToyModel isolates the search; PhysioModelV1 is what a user runs. | Spec §6.2 says the ToyModel exists to prove the search's scaling. |
```

- [ ] **Step 5: Run** `uv run pytest -q` — Expected: `394 passed`.
- [ ] **Step 6: Commit** — `git add -A && git commit -m "test: pin the --out check; log M4 decisions"`.

---

### Task 2: Batch methods on PhysioModelV1

**Files:**
- Create: `engine/optimiser/model/batch.py`, `tests/unit/test_physio_batch.py`
- Modify: `engine/optimiser/model/physio_v1.py`

**Interfaces:**
- Produces, in `optimiser.model.batch`:

```python
@runtime_checkable
class BatchModel(Protocol):
    def step_batch(self, states: np.ndarray, workout: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]: ...
    def box_index_batch(self, states: np.ndarray, eps: Any) -> np.ndarray: ...
    def box_count(self, eps: Any) -> int: ...
```

- Produces, on `PhysioModelV1`:

```python
def step_batch(self, states: np.ndarray, workout: Workout) -> tuple[np.ndarray, np.ndarray, np.ndarray]
    # states: float64, shape (S, len(sports) + len(components)); S may be 0.
    # Returns (feasible, next_states, costs):
    #   feasible     bool, shape (S,)              — row i is feasible exactly when step(tuple(states[i]), day, workout).feasible
    #   next_states  float64, shape (F, width)     — the feasible rows, in their input order
    #   costs        float64, shape (F,)
    # ValueError naming the id for a workout the model was not built with.

def box_index_batch(self, states: np.ndarray, eps: PhysioEps) -> np.ndarray
    # int64, shape (S,). Rows i and j get the same index exactly when box_key gives them the same tuple.
    # Mixed radix over the per-dimension keys of box_key, in box_key's order:
    #   index = ((k_0 · r_1 + k_1) · r_2 + k_2) …   with r_d the number of boxes in dimension d.

def box_count(self, eps: PhysioEps) -> int
    # the product of the radices: every box index lies in [0, box_count).
    # Radix of a fitness dimension: int((z_hi − z_lo) // width) + 1 (1 when z_hi == z_lo); of a fatigue dimension: boxes.
```

Rules:

- Every equation is the one in `step` / `box_key`, applied to columns. Accumulate each sum over sports or components with elementwise operations exactly as the scalar code does: where it calls the built-in `sum()` over floats (compensated, Neumaier, in Python 3.12), reproduce that with `_python_sum` (Global Constraints).
- The tolerance check uses pre-step fitness, the cap check post-step fatigue, exactly as in `step`; rest skips both.
- `step_batch` must not allocate per row: no Python loop over rows.
- The three batch methods read only fields the constructor stored.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_physio_batch.py`

```python
import numpy as np, pytest
from datetime import date
from hypothesis import given, settings, strategies as st
from optimiser.catalogue.schema import load_catalogue
from optimiser.model.batch import BatchModel
from physio_fixtures import PINNED, marathon_model, physio_inputs, tri_model
from toy_fixtures import MODEL as TOY

DAY = date(2027, 1, 4)
MODELS = {"exponential": tri_model(),
          "power": tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "power"}),
          "logistic": tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "logistic"}),
          "marathon": marathon_model()}
WORKOUTS = {"marathon": physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000).workouts}

def workouts(name): return WORKOUTS.get(name, physio_inputs().workouts)

@st.composite
def state_matrix(draw, model):
    rows = draw(st.integers(0, 12))
    caps = [PINNED["fatigue_cap"][c] for c in model.components]
    def row():
        kind = draw(st.sampled_from(["plain", "plain", "near_cap", "very_fit", "zero"]))
        if kind == "zero":
            return [0.0] * (len(model.sports) + len(caps))
        fit_hi = {"plain": 1.5, "near_cap": 1.0, "very_fit": 3.0}[kind]
        fat_lo = 0.97 if kind == "near_cap" else 0.0
        return ([draw(st.floats(0, fit_hi)) for _ in model.sports]
                + [draw(st.floats(fat_lo * c, c)) for c in caps])
    return np.array([row() for _ in range(rows)], dtype=np.float64).reshape(rows, len(model.sports) + len(caps))

def test_protocol_membership():
    assert isinstance(tri_model(), BatchModel) and not isinstance(TOY, BatchModel)

@pytest.mark.parametrize("name", list(MODELS))
@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_step_batch_matches_step_row_by_row(name, data):
    model = MODELS[name]
    states = data.draw(state_matrix(model))
    w = data.draw(st.sampled_from(workouts(name)))
    feasible, nxt, costs = model.step_batch(states, w)
    scalar = [model.step(tuple(r), DAY, w) for r in states.tolist()]
    assert feasible.dtype == np.bool_ and feasible.tolist() == [r.feasible for r in scalar]       # bit-identical decisions
    kept = [r for r in scalar if r.feasible]
    assert nxt.shape == (len(kept), states.shape[1]) and costs.shape == (len(kept),)
    for got_state, got_cost, r in zip(nxt.tolist(), costs.tolist(), kept):
        assert got_state == pytest.approx(r.next_state, rel=1e-12, abs=1e-12)
        assert got_cost == pytest.approx(r.cost, rel=1e-12, abs=1e-15)
        n = len(model.sports)
        assert got_state[n:] == list(r.next_state[n:])                                           # fatigue is bit-identical

@pytest.mark.parametrize("name", list(MODELS))
@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_box_index_matches_box_key(name, data):
    model = MODELS[name]
    eps = model.default_eps(data.draw(st.sampled_from([0.5, 1.0, 2.0])))
    states = data.draw(state_matrix(model))
    index = model.box_index_batch(states, eps)
    keys = [model.box_key(tuple(r), eps) for r in states.tolist()]
    assert index.dtype == np.int64 and index.shape == (len(keys),)
    assert all(0 <= i < model.box_count(eps) for i in index.tolist())
    for i in range(len(keys)):
        for j in range(len(keys)):
            assert (index[i] == index[j]) == (keys[i] == keys[j])

def test_box_count_is_the_product_of_the_spec_box_counts():
    assert tri_model().box_count(tri_model().default_eps()) == 7 * 15 * 10 * 15 * 15 * 5

def test_empty_input_gives_empty_output():
    model = tri_model()
    feasible, nxt, costs = model.step_batch(np.empty((0, 6)), load_catalogue().by_id("bike_easy_60"))
    assert (feasible.shape, nxt.shape, costs.shape) == ((0,), (0, 6), (0,))
    assert model.box_index_batch(np.empty((0, 6)), model.default_eps()).shape == (0,)

def test_all_rows_infeasible():
    model = tri_model()
    wrecked = np.array([[0.5, 0.5, 0.5, 5000.0, 5000.0, 5000.0]] * 3)
    feasible, nxt, costs = model.step_batch(wrecked, load_catalogue().by_id("bike_easy_60"))
    assert feasible.tolist() == [False] * 3 and nxt.shape == (0, 6) and costs.shape == (0,)
    assert model.step_batch(wrecked, load_catalogue().by_id("rest"))[0].tolist() == [True] * 3

def test_unknown_workout_and_bad_shape_are_errors():
    with pytest.raises(ValueError, match="bike_easy_60"):
        marathon_model().step_batch(np.zeros((1, 3)), load_catalogue().by_id("bike_easy_60"))
    with pytest.raises(ValueError):
        tri_model().step_batch(np.zeros((2, 5)), load_catalogue().by_id("rest"))

def test_box_index_that_would_overflow_is_refused():
    model = tri_model()
    with pytest.raises(ValueError, match="box"):
        model.box_count(model.default_eps(1e-9))             # ~10^9 boxes per dimension: far beyond int64
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_physio_batch.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement** `batch.py` and the three methods. `box_count` raises `ValueError` (message containing `box`) when the product of the radices exceeds 2⁶² ; `box_index_batch` calls it first.
- [ ] **Step 4: Run** the same command — Expected: `14 passed`. Then `uv run pytest -q` — all pass.
- [ ] **Step 5: Commit** — `git commit -m "feat: batch step and box index for PhysioModelV1"`.

---

### Task 3: The batch ε search

**Files:**
- Create: `engine/optimiser/search/batch.py`, `tests/property/test_batch_search.py`

**Interfaces:**
- Consumes: `SearchProblem`, `SearchResult`, `SearchMeta`, `NoFeasibleSchedule` (`search/problem.py`); `BatchModel` (Task 2); the reference `solve` (`search/dp.py`) only in tests.
- Produces:

```python
def solve_batch(problem: SearchProblem, eps: Any,
                progress: Callable[[int, int], None] | None = None) -> SearchResult
# ε mode only. TypeError if problem.model is not a BatchModel. ValueError if eps is None.
# meta.mode == "eps"; meta.eps == repr(eps); the other meta fields as in the reference search.
```

Algorithm — the reference search's, on arrays. A layer is `states` (float64, S × width), `week` (int64, S: 15-minute units used this week) and `cost` (float64, S). The first layer's parent is one row: the problem's initial state, week 0, cost 0. For day d = 0 … D−1 (`day = start_date + d`, K = number of workouts):

1. For each workout code c in order: select the rows with `week + units[c] ≤ ceiling_units`; call `model.step_batch` on them; for the feasible ones record parent row p, code c, the next state, `week[p] + units[c]`, `cost[p] + step cost`.
2. Concatenate the records of all workouts and order them by `p · K + c`. This is the reference search's generation order (parent first, then workout code); everything after depends on it.
3. If `day` is a Sunday: when `d ≥ 6` drop the records whose week counter is 0; then set every counter to 0.
4. Prune: `group = week · box_count + box_index`. Keep, in each group, the record with the lowest cost, and among equal costs the earliest in generation order (`np.lexsort` over position, cost, group; take the first of each run). Put the survivors back in generation order.
5. No survivors → `NoFeasibleSchedule` with the wording the reference search uses in ε mode (naming the date, saying ε-merging can discard the only labels able to meet the weekly rules and that exact mode or a finer ε may find one).
6. Store the layer's parents as `uint32` and codes as `uint8`; call `progress(d + 1, D)`.

Final selection is done with the scalar methods, one surviving row at a time: `t = race_performance(overnight(tuple(row)), event, stratum)`; lowest `(0, cost, t)` if `t ≤ goal_seconds` else `(1, t, cost)`; the first row wins ties. Walk the backpointers to rebuild the schedule.

- [ ] **Step 1: Write the tests** in `tests/property/test_batch_search.py`

```python
import pytest
from datetime import date, timedelta
from hypothesis import given, settings, strategies as st
from checks import simulate
from optimiser.search.batch import solve_batch
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule, SearchProblem
from physio_fixtures import PINNED, marathon_model, physio_inputs, tri_model
from toy_fixtures import tiny_problem

TRI_WORKOUTS = physio_inputs().workouts
MAR_WORKOUTS = physio_inputs(goal_event_id="synthetic-marathon", goal_time_seconds=13000).workouts
POWER = tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "power"})

@st.composite
def problems(draw):
    """Medium problems: big enough for boxes to merge labels, small enough for the reference search."""
    name = draw(st.sampled_from(["tri", "tri", "power", "marathon"]))
    model = {"tri": tri_model(), "power": POWER, "marathon": marathon_model()}[name]
    pool = MAR_WORKOUTS if name == "marathon" else TRI_WORKOUTS
    k = draw(st.integers(3, 7))
    chosen = (pool[0],) + tuple(draw(st.permutations(pool[1:]))[: k - 1])           # rest + k−1 others
    caps = [PINNED["fatigue_cap"][c] for c in model.components]
    if draw(st.booleans()):
        state = model.initial_state()
    else:
        state = tuple([draw(st.floats(0, 1.5)) for _ in model.sports] + [draw(st.floats(0, c)) for c in caps])
    start = date(2027, 1, 1) + timedelta(days=draw(st.integers(0, 364)))
    return (SearchProblem(model=model, workouts=chosen, start_date=start, num_days=draw(st.integers(1, 12)),
                          ceiling_minutes=draw(st.integers(0, 600)),
                          goal_seconds=model.race_performance(state) + draw(st.integers(-600, 300)),
                          initial_state=state),
            model.default_eps(draw(st.sampled_from([1.0, 2.0, 4.0]))))

def outcome(r):
    return (r.qualified, r.schedule, r.meta.labels_per_layer, r.meta.max_labels, r.meta.layers, r.meta.mode)

@settings(max_examples=120, deadline=None)
@given(problems())
def test_batch_search_reproduces_the_reference_search(case):
    problem, eps = case
    try:
        ref = solve(problem, "eps", eps)
    except NoFeasibleSchedule:
        with pytest.raises(NoFeasibleSchedule, match="exact mode"):
            solve_batch(problem, eps)
        return
    got = solve_batch(problem, eps)
    assert outcome(got) == outcome(ref)                              # same schedule, same labels in every layer
    assert got.total_cost == pytest.approx(ref.total_cost, rel=1e-9, abs=1e-12)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, rel=1e-12)
    assert got.meta.eps == ref.meta.eps
    assert simulate(problem, got.schedule) == pytest.approx((got.total_cost, got.predicted_seconds), rel=1e-9, abs=1e-9)

def week_problem(ceiling, days=7):
    by_id = {w.id: w for w in TRI_WORKOUTS}
    workouts = tuple(by_id[i] for i in ("rest", "bike_easy_60", "run_easy_45"))
    m = tri_model()
    return SearchProblem(model=m, workouts=workouts, start_date=date(2027, 1, 4), num_days=days,
                         ceiling_minutes=ceiling, goal_seconds=19000, initial_state=m.initial_state())

def test_full_week_forces_a_session_and_matches_the_reference():
    p, eps = week_problem(600), tri_model().default_eps()
    got, ref = solve_batch(p, eps), solve(p, "eps", eps)
    assert outcome(got) == outcome(ref) and sum(w != "rest" for w in got.schedule) >= 1

def test_no_feasible_schedule_names_exact_mode():
    with pytest.raises(NoFeasibleSchedule, match="exact mode"):
        solve_batch(week_problem(10), tri_model().default_eps())

def test_progress_and_meta():
    seen = []
    p, eps = week_problem(600, days=3), tri_model().default_eps(2.0)
    r = solve_batch(p, eps, progress=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]
    assert (r.meta.mode, r.meta.eps, r.meta.layers) == ("eps", repr(eps), 3)
    assert len(r.meta.labels_per_layer) == 3 and r.meta.max_labels == max(r.meta.labels_per_layer) and r.meta.runtime_s >= 0

def test_same_input_gives_the_same_schedule():
    p, eps = week_problem(600, days=10), tri_model().default_eps()
    assert solve_batch(p, eps).schedule == solve_batch(p, eps).schedule

def test_a_model_without_batch_methods_is_refused():
    with pytest.raises(TypeError, match="batch"):
        solve_batch(tiny_problem(990), object())

def test_eps_is_required():
    with pytest.raises(ValueError):
        solve_batch(week_problem(600, days=2), None)
```

- [ ] **Step 2: Run** `uv run pytest tests/property/test_batch_search.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement `solve_batch`** following the algorithm above. No Python loop over labels except in the final selection.
- [ ] **Step 4: Check the comparison has teeth.** Temporarily change step 4 to keep the *last* record on a cost tie, run `uv run pytest tests/property/test_batch_search.py -q -k reproduces` — Expected: FAIL. Revert. Then temporarily skip the reordering of step 2 (leave records grouped by workout) — Expected: FAIL. Revert; confirm `git diff -- engine` shows only your new file's intended content.
- [ ] **Step 5: Run** `uv run pytest tests/property/test_batch_search.py -q --durations=5` — Expected: `7 passed`. If the property test takes over two minutes, lower `max_examples` rather than shrinking the problems, and say so.
- [ ] **Step 6: Measure and report** (not a test): run the reference and the batch search on the example athlete's 14-day block at the spec's ε sizes (`build_problem` on `physio_inputs(block_start_date="2027-04-11")`, `default_eps()`), and put both run times and the label counts in your report.
- [ ] **Step 7: Commit** — `git commit -m "feat: batch epsilon search on arrays"`.

---

### Task 4: Planning uses the batch search

**Files:**
- Modify: `engine/optimiser/planning/plan.py`, `tests/unit/test_plan.py`

**Interfaces:**
- Produces: `make_plan(..., mode="eps", eps_scale=1.0, progress=None, use_batch: bool = True)`.
  - ε mode with `use_batch=True` and a model that is a `BatchModel` calls `solve_batch(problem, eps, progress)`; otherwise the reference `solve(problem, mode, eps, progress)`. Exact mode always uses the reference search.
  - `plan.py` imports both at module level (`from optimiser.search.batch import solve_batch`, `from optimiser.search.dp import solve`) and calls those names positionally; the retry rule applies to whichever is used.
  - The replay check passes when `math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6)` holds for both the cost and the time.

- [ ] **Step 1: Update and add tests** in `tests/unit/test_plan.py`.
  - The two retry tests (`test_eps_mode_retries_with_a_finer_eps`, `test_eps_mode_gives_up_after_the_configured_retries`) replace `plan_module.solve_batch` (signature `(problem, eps, progress=None)`) instead of `plan_module.solve`; their assertions stay.
  - Add:

```python
def test_batch_and_reference_search_give_the_same_plan():
    fast, slow = plan(7, eps_scale=2.0), plan(7, eps_scale=2.0, use_batch=False)
    assert [d.workout_id for d in fast.days] == [d.workout_id for d in slow.days]
    assert fast.predicted_finish_seconds == pytest.approx(slow.predicted_finish_seconds, rel=1e-12)
    assert fast.total_fatigue_cost == pytest.approx(slow.total_fatigue_cost, rel=1e-9)
    assert fast.search_meta.max_labels == slow.search_meta.max_labels

def test_exact_mode_never_uses_the_batch_search(monkeypatch):
    monkeypatch.setattr(plan_module, "solve_batch", lambda *a, **k: pytest.fail("batch search used in exact mode"))
    assert len(plan(2, SMALL, mode="exact").days) == 2

def test_use_batch_false_uses_the_reference_search(monkeypatch):
    monkeypatch.setattr(plan_module, "solve_batch", lambda *a, **k: pytest.fail("batch search used"))
    assert len(plan(3, SMALL, eps_scale=2.0, use_batch=False).days) == 3
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_plan.py -q` — Expected: the changed and new tests FAIL.
- [ ] **Step 3: Implement** the change in `plan.py`.
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all pass.
- [ ] **Step 5: Run by hand** and put the timings in your report:

```bash
uv run optimiser events build-fixture --db /tmp/strideopt-events.sqlite
time uv run optimiser plan --profile cli/examples/profile_703_3weeks.json --db /tmp/strideopt-events.sqlite --out /tmp/plan3.json
time uv run optimiser plan --profile cli/examples/profile_703.json --db /tmp/strideopt-events.sqlite --progress --out /tmp/plan16.json
```

The second is the full 16-week example at the spec's ε sizes. If it has not finished after 15 minutes, stop it and report how far `--progress` got.

- [ ] **Step 6: Commit** — `git commit -m "feat: planning uses the batch search for epsilon mode"`.

---

### Task 5: Benchmark harness and instances

**Files:**
- Create: `benchmarks/__init__.py`, `benchmarks/harness.py`, `benchmarks/worker.py`, `benchmarks/problems.py`, `tests/unit/test_bench_harness.py`

**Interfaces:**
- Produces, in `benchmarks.harness`:

```python
@dataclass(frozen=True)
class Measurement:
    ok: bool                    # False when the run timed out or failed
    runtime_s: float | None     # the search's own wall time, measured inside the worker
    peak_rss_mb: float | None   # the worker process's peak resident memory
    result: dict                # what the job returned (JSON-serialisable); {} when not ok
    note: str                   # "" | "timed out after N s" | "failed: <last stderr line>"

def measure(job: str, params: dict, timeout_s: float) -> Measurement
    # runs `python -m benchmarks.worker` in a fresh subprocess, passing {"job": job, "params": params} as JSON on stdin;
    # the worker prints one JSON object {"runtime_s", "peak_rss_mb", "result"} on stdout

def linear_fit(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float, float]   # slope, intercept, R²
def machine_info() -> dict      # python version, platform, processor, cpu count, git commit (short), date
```

- Produces, in `benchmarks.worker`: `JOBS: dict[str, Callable[[dict], dict]]` and `main()`. Peak memory is `VmHWM` from `/proc/self/status` (the worker's own peak, reset on exec), with `resource.getrusage(RUSAGE_SELF).ru_maxrss` as the fallback where `/proc` is not available (kilobytes on Linux, bytes on macOS). (Corrected after the final review: this line first named `ru_maxrss` alone.) A job times its own search with `time.perf_counter()` and returns it under `"runtime_s"` in its result; `main` lifts that to the top level.
- Produces, in `benchmarks.problems`: the fixed instances, as plain functions that build a `SearchProblem`:

```python
def fixture_db() -> Path                                  # builds the synthetic fixture once per process into a temp dir
def toy_problem(days: int, k: int) -> SearchProblem
def physio_problem(days: int, k: int | None = None, profile_changes: dict | None = None) -> tuple[SearchProblem, PhysioModelV1]
```

`toy_problem(days, k)`: start Monday 2027-01-04; model `ToyModel(fitness_decay=1, fatigue_decay=2, fatigue_cap=10, fitness_cap=40, base_time_s=20000, seconds_per_fitness=30, race_fatigue_penalty_s=20, initial_fitness=5, initial_fatigue=0)`; workouts: `rest` plus `k − 1` workouts `w1 … w{k−1}` with `duration_min = 15 · (1 + (i mod 8))`, `gain = 1 + (i mod 4)`, `load = 1 + (i mod 6)`; ceiling 600 minutes; goal `20000 − 30 · 12` seconds.

`physio_problem(days, k, profile_changes)`: the example profile `cli/examples/profile_703.json` with the race on 2027-04-25 and `block_start_date` = race − `days`, plus `profile_changes`; the packaged config and catalogue; when `k` is given, only the first `k` workouts in scope (rest first).

Jobs the worker provides in this task: `"sleep"` (`params = {"seconds": s}`: sleeps, returns `{"runtime_s": s}`), `"allocate"` (`{"mb": n}`: allocates that many megabytes and writes to every page, so they count as resident; returns `{"runtime_s": 0.0}`), `"fail"` (raises). The benchmark tasks add theirs.

The time-out note is `f"timed out after {timeout_s:g} s"`. `measure` runs the worker with the repository root as its working directory (the parent of the `benchmarks` package), so `python -m benchmarks.worker` resolves wherever `measure` is called from.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_bench_harness.py`

```python
import pytest
from benchmarks.harness import linear_fit, machine_info, measure
from benchmarks.problems import physio_problem, toy_problem

def test_measure_reports_time_and_memory():
    m = measure("allocate", {"mb": 200}, timeout_s=30)
    assert m.ok and m.note == "" and m.peak_rss_mb > 200 and m.runtime_s == 0.0

def test_fresh_process_per_measurement():
    big, small = measure("allocate", {"mb": 300}, 30), measure("allocate", {"mb": 10}, 30)
    assert small.peak_rss_mb < big.peak_rss_mb - 200

def test_timeout_is_reported_not_raised():
    m = measure("sleep", {"seconds": 30}, timeout_s=1)
    assert (m.ok, m.runtime_s, m.result) == (False, None, {}) and m.note == "timed out after 1 s"

def test_failure_is_reported_not_raised():
    m = measure("fail", {}, timeout_s=30)
    assert not m.ok and m.note.startswith("failed:")

def test_unknown_job_is_a_failure():
    assert not measure("no_such_job", {}, timeout_s=30).ok

def test_linear_fit():
    slope, intercept, r2 = linear_fit([1, 2, 3, 4], [3, 5, 7, 9])
    assert (slope, intercept, r2) == pytest.approx((2, 1, 1))
    assert linear_fit([1, 2, 3, 4], [1, 4, 9, 16])[2] < 1

def test_machine_info_has_the_fields_the_report_prints():
    assert {"python", "platform", "cpu_count", "commit", "date"} <= set(machine_info())

def test_benchmark_instances_are_fixed():
    a, b = toy_problem(14, 6), toy_problem(14, 6)
    assert (a.num_days, len(a.workouts), a.start_date.isoformat()) == (14, 6, "2027-01-04")
    assert [w.id for w in a.workouts] == [w.id for w in b.workouts] == ["rest", "w1", "w2", "w3", "w4", "w5"]
    p, model = physio_problem(21, k=5)
    assert (p.num_days, len(p.workouts), p.workouts[0].id) == (21, 5, "rest")
    assert p.initial_state == model.initial_state()
    assert len(physio_problem(7)[0].workouts) == 41
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_bench_harness.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement** the four modules. `measure` uses `subprocess.run([sys.executable, "-m", "benchmarks.worker"], input=…, capture_output=True, text=True, timeout=timeout_s)`.
- [ ] **Step 4: Run** the same command — Expected: `8 passed`.
- [ ] **Step 5: Commit** — `git commit -m "feat: benchmark harness and fixed instances"`.

---

### Task 6: Scaling and speed-up benchmarks

**Files:**
- Create: `benchmarks/scaling.py`, `benchmarks/speedup.py`
- Modify: `benchmarks/worker.py` (add jobs)
- Test: `tests/integration/test_benchmarks.py` (create)

**Interfaces:**
- Jobs added to `benchmarks.worker.JOBS`:
  - `"search"` — `params = {"model": "toy" | "physio", "days": int, "k": int | None, "engine": "reference" | "batch" | "exact" | "brute_force", "eps_scale": float | None}`. Builds the instance from `benchmarks.problems`, runs the search, returns `{"runtime_s", "max_labels", "total_labels", "qualified", "predicted_seconds", "total_cost", "schedules_evaluated"}` (`total_labels` = Σ labels per layer; `schedules_evaluated` only for brute force). Toy ε uses `ToyEps(fitness=2.0, fatigue=2.0)` scaled by `eps_scale`.
- Produces: each benchmark module has `run(quick: bool, timeout_s: float) -> dict` returning a JSON-serialisable result with a `"rows"` list (one dict per measurement, including `ok` and `note`) and, where it applies, a `"fit"` dict.

`benchmarks/scaling.py`:

| Benchmark | Full sizes | Quick sizes |
|---|---|---|
| 1a. Block length, PhysioModelV1, batch ε at `eps_scale` 1 | 8, 12, 16, 20, 24 weeks | 1, 2 weeks |
| 1b. Block length, ToyModel, reference ε at `eps_scale` 1, K = 9 | 8, 12, 16, 20, 24 weeks | 1, 2 weeks |
| 2. Catalogue size, PhysioModelV1, batch ε at `eps_scale` 1, 4-week block | K = 5, 10, 20, 30, 41 | K = 3, 5 on a 1-week block |

Each row records days, K, run time, peak memory, max labels, total labels. 1a and 1b each get `linear_fit(days, runtime_s)` over the rows that finished (slope, intercept, R², and how many rows the fit used); a fit is reported only from 3 rows up.

`benchmarks/speedup.py` (benchmark 3):

| Instance | Engines compared | Quick |
|---|---|---|
| ToyModel, D = 7, K = 9 (9⁷ ≈ 4.8 million schedules, spec §9) | brute force vs exact DP | D = 5, K = 5 |
| PhysioModelV1, D = 6, K = 5 (15,625 schedules) | brute force vs exact DP | D = 3, K = 4 |
| PhysioModelV1, 14-day block, full catalogue, `eps_scale` 1 | reference ε vs batch ε | 5-day block, `eps_scale` 2 |

Each row reports both run times and their ratio, and asserts in its result whether the two engines agreed (`"same_answer": bool`, comparing qualified, cost and time within 1e-9 relative).

- [ ] **Step 1: Write the smoke tests** in `tests/integration/test_benchmarks.py`

```python
import pytest
from benchmarks import scaling, speedup

def test_scaling_quick():
    out = scaling.run(quick=True, timeout_s=120)
    assert set(out) == {"block_length_physio", "block_length_toy", "catalogue_size"}
    for name in out:
        rows = out[name]["rows"]
        assert len(rows) == 2 and all(r["ok"] and r["runtime_s"] > 0 and r["peak_rss_mb"] > 0 and r["max_labels"] > 0 for r in rows)
    assert out["block_length_physio"]["rows"][1]["days"] == 14
    assert out["block_length_physio"]["fit"] is None                 # two rows: no fit claimed

def test_speedup_quick():
    out = speedup.run(quick=True, timeout_s=120)
    assert [r["instance"] for r in out["rows"]] == ["toy_exact_vs_brute_force", "physio_exact_vs_brute_force", "physio_batch_vs_reference"]
    assert all(r["ok"] and r["same_answer"] and r["ratio"] > 0 for r in out["rows"])
```

- [ ] **Step 2: Run** `uv run pytest tests/integration/test_benchmarks.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement** the `"search"` job and the two modules.
- [ ] **Step 4: Run** the same command — Expected: `2 passed`, in well under two minutes.
- [ ] **Step 5: Commit** — `git commit -m "feat: scaling and speed-up benchmarks"`.

---

### Task 7: ε-gap and plan-diagnostics benchmarks

**Files:**
- Create: `benchmarks/eps_gap.py`, `benchmarks/diagnostics.py`
- Modify: `benchmarks/worker.py` (add jobs), `tests/integration/test_benchmarks.py`

**Interfaces:**
- Jobs added: `"eps_gap_case"` and `"plan_diagnostics"` (below). Each module has `run(quick, timeout_s) -> dict`.

`benchmarks/eps_gap.py` (benchmark 4; decision M3-16 says ε-mode under-trains and under-qualifies, and this benchmark is where that is measured). A case is a small PhysioModelV1 problem on which brute force is the truth:

- 8-day block starting Monday 2027-04-05 (quick: 5 days), workouts `rest, bike_endurance_60, run_tempo_45, swim_endurance_45, bike_threshold_60` (K = 5: 390,625 schedules; quick: the first four).
- Athletes, as changes to the example profile: `trained` (no change), `untrained` (`recent_weekly_hours` all 0), `heavy` (`{"swim": 3, "bike": 8, "run": 5}`).
- Goals, relative to the brute-force best time `t*` of that athlete with a far goal: `far` (goal = `t* − 600`: nothing qualifies), `just_inside` (goal = `t* + 20`: the best plans qualify), `easy` (goal = `t* + 600`).
- For each athlete × goal, brute force once, then batch ε at `eps_scale` 0.25, 0.5, 1, 2 (quick: 1, 2).

Each row records: athlete, goal kind, `eps_scale`, brute-force and ε `(qualified, predicted_seconds, total_cost)`, `time_lost_s = ε time − brute-force time`, `false_not_qualified` (brute force qualifies, ε does not), `cost_ratio` (ε cost / brute-force cost when both qualify and the brute-force cost is > 0, else null), and the number of non-rest sessions in each schedule. The module result adds a `"summary"` keyed by the scale written as `f"{scale:g}"` (`"0.25"`, `"0.5"`, `"1"`, `"2"`): per `eps_scale`, the range of `time_lost_s` over the `far` cases, the count of `false_not_qualified` over the `just_inside` cases, and the range of `cost_ratio`.

`benchmarks/diagnostics.py` (benchmark 5): one plan for the reference athlete — `cli/examples/profile_703.json`, 16 weeks, batch ε at `eps_scale` 1 (quick: the 3-week example at `eps_scale` 2) — through `make_plan`, reported as:

- `predicted_finish_seconds`, `goal_seconds`, `baseline_finish_seconds`, `qualified`, `total_fatigue_cost`, `runtime_s`, `max_labels`;
- `weekly_hours`: hours used per calendar week, in order, with the ceiling;
- `sport_share`: fraction of total minutes per sport (`swim`, `bike`, `run`; a brick's minutes are split by its segments' sports);
- `sessions_per_week`;
- `taper`: `{"peak_week_hours", "final_week_hours", "final_week_fraction_of_peak", "present"}` where `present` is `final_week_hours < 0.6 · peak_week_hours` (the 0.6 is a reporting threshold, stated in the report; spec §9 calls a taper "a model sanity check, not a guarantee");
- `longest_rest_run_days`, `days_without_rest_longest_run`.

- [ ] **Step 1: Add the smoke tests** to `tests/integration/test_benchmarks.py`

```python
from benchmarks import diagnostics, eps_gap

def test_eps_gap_quick():
    out = eps_gap.run(quick=True, timeout_s=180)
    rows = out["rows"]
    assert len(rows) == 3 * 3 * 2 and all(r["ok"] for r in rows)                      # athletes × goals × scales
    for r in rows:                                                                     # ε can never beat brute force on the objective
        if r["goal"] == "far":
            assert not r["brute_force"]["qualified"] and r["time_lost_s"] >= -1e-6
        else:
            assert r["brute_force"]["qualified"]
            if r["eps"]["qualified"]:
                assert r["eps"]["total_cost"] >= r["brute_force"]["total_cost"] - 1e-9
    assert not any(r["false_not_qualified"] for r in rows if r["goal"] == "far")
    assert set(out["summary"]) == {"1", "2"}

def test_diagnostics_quick():
    out = diagnostics.run(quick=True, timeout_s=180)
    assert out["ok"] and len(out["weekly_hours"]) == 3 and out["weekly_hours"][0]["ceiling_hours"] == 10
    assert sum(out["sport_share"].values()) == pytest.approx(1.0)
    assert set(out["taper"]) == {"peak_week_hours", "final_week_hours", "final_week_fraction_of_peak", "present"}
    assert out["baseline_finish_seconds"] == pytest.approx(19156.46, abs=1)
```

- [ ] **Step 2: Run** `uv run pytest tests/integration/test_benchmarks.py -q` — Expected: the new tests FAIL.
- [ ] **Step 3: Implement** the two modules and their jobs. Brute force is the truth on the objective of spec §2: when nothing qualifies, no ε plan can have a better time; when brute force qualifies, no qualifying ε plan can have a lower cost (it may well have a different time). If ε ever beats brute force on the objective by more than rounding, that is a bug in one of them: stop and report it.
- [ ] **Step 4: Run** the same command — Expected: `4 passed`.
- [ ] **Step 5: Commit** — `git commit -m "feat: epsilon-gap and plan-diagnostics benchmarks"`.

---

### Task 8: The report

**Files:**
- Create: `benchmarks/report.py`, `benchmarks/report.md` (generated by running it)
- Modify: `tests/integration/test_benchmarks.py`, `CLAUDE.md` (untracked; edit on disk only)

**Interfaces:**
- Produces: `benchmarks.report.build(quick: bool, timeout_s: float) -> dict` (runs the four benchmark modules, returns their results plus `machine_info()`), `render(results: dict) -> str` (Markdown), and `main()` for `uv run python -m benchmarks.report [--quick] [--timeout S] [--out PATH] [--json PATH]` (defaults: full sizes, 900 s per measurement, `benchmarks/report.md`).

The report's sections, in order: a header with the machine, commit, date and whether this was a quick run; "How to reproduce" (the command); "1. Run time and memory against block length" (a table per model, then the linear fit as "run time ≈ a + b · days, R² = …" or "fewer than three runs finished: no fit"); "2. Run time against catalogue size"; "3. Speed-up" (a table; the ratio is stated as measured on that instance and nothing more); "4. ε-mode against brute force" (the per-scale summary table, then the full table); "5. Plan diagnostics for the reference athlete" (weekly hours, sport share, the taper line); "What these numbers do not show" (fixed text below). A row that did not finish shows its note in place of numbers.

Fixed closing text of the report:

```
- Every model parameter is an unfitted placeholder (see model_provenance), so section 5 describes the machinery, not good training.
- Run times are single runs on one machine; they are not averaged and vary between runs.
- Section 4 uses brute force as the truth, so it covers only blocks of about a week with five workouts. It says nothing measured about the ε gap on full-length blocks.
- The spec's latency target (a 16-week block in about a minute) is compared against section 1 as measured; nothing here is extrapolated.
```

- [ ] **Step 1: Add the smoke tests, and run the quick benchmarks once for the whole file.** Add a module-scoped fixture `results` that calls `report.build(quick=True, timeout_s=180)` once, and change the four existing smoke tests to read `results["scaling"]`, `results["speedup"]`, `results["eps_gap"]` and `results["diagnostics"]` instead of calling each module's `run` again (their assertions stay). Then add:

```python
from benchmarks import report

@pytest.fixture(scope="module")
def results():
    return report.build(quick=True, timeout_s=180)

def test_report_quick(results):
    text = report.render(results)
    for heading in ("## 1. Run time and memory against block length", "## 2. Run time against catalogue size",
                    "## 3. Speed-up", "## 4. ε-mode against brute force", "## 5. Plan diagnostics",
                    "## What these numbers do not show"):
        assert heading in text
    assert "quick run" in text and "no fit" in text and results["machine"]["commit"] in text

def test_report_shows_a_timed_out_row_instead_of_numbers(results):
    import copy
    broken = copy.deepcopy(results)
    broken["scaling"]["block_length_physio"]["rows"][0] |= {"ok": False, "runtime_s": None, "note": "timed out after 900 s"}
    assert "timed out after 900 s" in report.render(broken)
```

- [ ] **Step 2: Run** `uv run pytest tests/integration/test_benchmarks.py -q` — Expected: the new tests FAIL.
- [ ] **Step 3: Implement `report.py`.**
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all pass. Note the suite's total run time in your report; if the benchmark smoke tests add more than about three minutes, say so.
- [ ] **Step 5: Check the rendering on a quick run** — `uv run python -m benchmarks.report --quick --out /tmp/report-quick.md --json /tmp/report-quick.json`; read the Markdown and check that every section has rows and that no number contradicts another (for example a speed-up ratio that does not match its two run times). Do not commit a quick report. Commit: `git commit -m "feat: benchmark report generator"`.
- [ ] **Step 6: The full report is generated after this task's review**, by the controller: `uv run python -m benchmarks.report --json benchmarks/report.json` at full sizes (it can take up to about an hour), committed unedited as `benchmarks/report.md` and `benchmarks/report.json`; `CLAUDE.md` is then updated on disk with status "M4 complete; next M5 (API)", the benchmark command and the measured 16-week run time.

---

## Done when

- `uv run pytest -q` passes, including the property test that the batch search reproduces the reference search.
- `benchmarks/report.md` exists, generated by a full run on this machine, with all five sections.
- The PR description lists M4-1 … M4-8 as [PROPOSED] details, quotes the measured 16-week run time and the ε-gap summary from the report, and says whether the spec's latency target was met.
