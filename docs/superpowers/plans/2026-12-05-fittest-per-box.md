# Fittest per box, then cheapest — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ε-mode plans stop under-training: when today's cheapest-per-box search misses the goal, a second run keeps the fittest label per box, and the final pick chooses between the two plans.

**Architecture:** A pruning score on the model (predicted finish if the race were tomorrow, via a z → time table), a `keep` option on both ε searches, and a two-run driver in `engine/optimiser/search/two_runs.py` that `make_plan` uses for every ε plan, with time budgets so the API's deadlines still hold.

**Tech Stack:** Python 3.12, NumPy, pytest; `uv run pytest`.

**Spec:** `docs/superpowers/specs/2026-12-05-fittest-per-box-design.md` (and `docs/spec.md` §7.3, §7.5).

## Global Constraints

- Branch `fittest-per-box`. Never `git stash`. Never write in `data/` (reading `data/events.sqlite3` with `create=False` is fine). No push, no PR, no `vercel` commands.
- Commits: the owner is the sole author: **no `Co-Authored-By` trailer and no "Generated with" line**.
- The reference search (`search/dp.py`) and the array search (`search/batch.py`) keep the same labels in every layer (decision M4-2), with `keep="fittest"` as with `"cheapest"`.
- `keep` defaults to `"cheapest"` everywhere it is a parameter, so every existing caller and test keeps today's behaviour unless it asks.
- The final pick (§7.5, `final_pick`) and the replay check keep using `race_performance`; the pruning score only orders labels inside a box.
- Exp/pow-derived values compared between scalar and array code use a tolerance (decision M4-4); the pruning score uses no exp or pow, so its scalar and array versions must agree bit for bit.
- Numbers in docs come from measured runs on this machine, with the date; nothing extrapolated is stated as measured.

## Review Focus

- A search whose first (cheapest) run raises a state-dependent `NoFeasibleSchedule` must still try the fittest run, and raise the cheapest run's error if that fails too; a state-free refusal must raise at once without a second run (Task 3 tests both).
- Progress must never fall within one `make_plan` attempt: the web app reads a drop as "refining" (`web/src/generating/GeneratingScreen.tsx`) (Task 3 test).
- A deadline reached in the second run returns the first run's plan, not a timeout (Task 3 test).
- A goal reached exactly (`predicted == goal`) counts as reached, so no second run, as `final_pick` counts it (Task 3 test).
- An event with a single sport (marathon) and one with three (70.3) both score correctly: the carry-over term exists only between legs (Task 1 tests on both).

---

### Task 1: The pruning score

**Files:**
- Modify: `engine/optimiser/model/physio_v1.py` (new methods next to `race_performance` and in the batch section)
- Modify: `engine/optimiser/model/toy.py` (scalar `prune_score` only)
- Test: `tests/unit/test_prune_score.py` (new)

**Interfaces:**
- Produces: `PhysioModelV1.prune_score(state: PhysioState) -> float`, `PhysioModelV1.prune_score_batch(states: np.ndarray) -> np.ndarray` (shape `(rows,)`), `ToyModel.prune_score(state) -> float` (= `race_performance(overnight(state), None, None)`), module constant `PRUNE_TABLE_POINTS = 4001` in `physio_v1.py`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_prune_score.py`, using the existing fixtures (`physio_fixtures`: the example triathlete's model and a marathon model, as `tests/unit/test_physio_batch.py` builds them) and random states drawn inside the box range (fitness 0 to the box range's top, fatigue 0 to cap):
  - `test_scalar_and_array_scores_agree_bit_for_bit` — 500 random states per model: `model.prune_score_batch(arr)[i] == model.prune_score(tuple(arr[i]))` exactly, for both models.
  - `test_score_is_the_predicted_finish_if_the_race_were_tomorrow` — same states: `abs(score - model.race_performance(model.overnight(s))) < 0.05`.
  - `test_score_clamps_outside_the_curve` — a state with fitness far above the top and one at 0 with fatigue at cap: finite scores, within 0.05 s of `race_performance(overnight(s))`.
  - `test_toy_score_is_tomorrows_race` — `ToyModel.prune_score(s) == race_performance(overnight(s), None, None)`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_prune_score.py -q` — expect failures (`AttributeError: prune_score`).
- [ ] **Step 3: Implement.** The table, built lazily once per model: `grid = np.linspace(-Z_MAX, Z_MAX, PRUNE_TABLE_POINTS)` and per sport `[curve.z_to_time(float(z)) for z in grid]` (`Z_MAX` from `optimiser.events.quantiles`), stored as a float64 array per sport plus `inv_step = (PRUNE_TABLE_POINTS - 1) / (2 * Z_MAX)`. Per state, both versions compute, in this order:
  1. `fit_i = lam_i * f_i`, `fat_c = mu_c * x_c` (as `overnight`);
  2. `short_t = min(1, max(0, 1 - fit_t / reference_t))` if `reference_t > 0` else 0 (as `Readiness.carryover_penalty`);
  3. per sport `i`: `drag = sum over c of p[i][c] * fat_c / cap_c` and `carry = sum over t < i of carryover[t][i] * short_t`, summed with `sum` in the scalar and `python_sum` (from `optimiser.model.batch`) in the array version; `z = z_floor_i + fit_i - drag - carry`;
  4. lookup: `zc = min(max(z, -Z_MAX), Z_MAX)`, `x = (zc + Z_MAX) * inv_step`, `k = min(int(x), PRUNE_TABLE_POINTS - 2)` (array: `np.minimum(x.astype(np.int64), …)`), `t = tab[k] + (x - k) * (tab[k + 1] - tab[k])`;
  5. total over `self._race_order`: the sport's `t` or `self._transition_s[seg]`, summed with `sum` / `python_sum`.
  No matrix products (`@`) anywhere: they reorder the additions and break bit equality.
- [ ] **Step 4: Run** the new tests, then `uv run pytest tests/unit -q` — all pass.
- [ ] **Step 5: Commit** `model: the pruning score, tomorrow's predicted finish through a z-to-time table`.

### Task 2: The keep rule in both ε searches

**Files:**
- Modify: `engine/optimiser/search/labels.py` (`prune_eps`), `engine/optimiser/search/dp.py` (`solve`), `engine/optimiser/search/batch.py` (`solve_batch`, step 4), `engine/optimiser/search/problem.py` (`SearchMeta`), `engine/optimiser/model/batch.py` (`BatchModel` protocol docstring/method)
- Test: `tests/unit/test_labels.py`, `tests/property/test_batch_search.py`, `tests/unit/test_dp.py`

**Interfaces:**
- Consumes: `prune_score`, `prune_score_batch` (Task 1).
- Produces: `Keep = Literal["cheapest", "fittest"]` in `search/problem.py`; `prune_eps(cands, model, eps, keep: Keep = "cheapest")`; `solve(problem, mode, eps, progress, keep: Keep = "cheapest")`; `solve_batch(problem, eps, progress, keep: Keep = "cheapest")`; `SearchMeta` gains, at the end with defaults, `keep: str | None = None` (the rule used in ε mode, else None), `runs: int = 1`, `second_run_cut: bool = False`.

- [ ] **Step 1: Write the failing tests.**
  - `test_labels.py::test_eps_fittest_keeps_the_lowest_score_per_box` — a stub model whose `box_key` puts three candidates in one box and `prune_score` returns `state[0]`: the lowest score survives even though it is not the cheapest; another box's single candidate survives; order of survivors is the input order.
  - `test_labels.py::test_eps_fittest_ties_go_to_the_cheaper_then_the_first` — equal scores: the cheaper wins; equal score and cost: the earlier wins.
  - `test_batch_search.py`: parametrise the three existing parity tests (`test_batch_search_reproduces_the_reference_search`, `..._with_week_rules`, `..._for_an_untrained_athlete`) over `keep in ("cheapest", "fittest")`, passing `keep` to both searches; they compare schedules, costs, times and `labels_per_layer` as today.
  - `test_batch_search.py::test_meta_records_the_keep_rule` — `solve_batch(p, eps, keep="fittest").meta.keep == "fittest"`; default `"cheapest"`; `solve(p, "exact").meta.keep is None`.
  - `test_dp.py::test_exact_mode_refuses_a_keep_rule` — `solve(p, "exact", None, keep="fittest")` raises `ValueError` naming `keep`.
  - `test_dp.py::test_unknown_keep_rule_is_refused` — `keep="fastest"` raises `ValueError` in `solve` and `solve_batch`.
- [ ] **Step 2: Run** them — expect failures (unexpected keyword `keep`).
- [ ] **Step 3: Implement.** `prune_eps`: per key keep the minimum of `(score, cost, index)` when fittest (score from `model.prune_score(cand.state)`, computed once per candidate), today's rule otherwise. `solve`: pass `keep` to `prune_eps`; validate as in the tests. `solve_batch` step 4: when fittest, `ranked = np.lexsort((position, ncost, model.prune_score_batch(nxt), group))`; otherwise unchanged. `SearchMeta(keep=...)` in both. Add `prune_score_batch` to the `BatchModel` protocol.
- [ ] **Step 4: Run** `uv run pytest tests/unit tests/property/test_batch_search.py -q` — all pass.
- [ ] **Step 5: Commit** `search: keep the fittest label per box on request, in both ε searches`.

### Task 3: Two runs in every ε plan, today's first

**Files:**
- Create: `engine/optimiser/search/two_runs.py`
- Modify: `engine/optimiser/planning/plan.py` (`make_plan`, `_solve_eps`, `_solve_eps_once`, `_assemble`), `engine/optimiser/planning/result.py` (`SearchSummary`), `api/worker.py` (`plan_with_deadline`)
- Test: `tests/unit/test_two_runs.py` (new), `tests/unit/test_plan.py`, `tests/integration/test_training_rules.py` (runner regression), the API test that covers `plan_with_deadline` (`tests/api/`)

**Interfaces:**
- Consumes: `solve`, `solve_batch` with `keep` (Task 2).
- Produces:
  - `solve_eps_two_runs(problem, eps, progress=None, *, batch=True, deadline: float | None = None) -> SearchResult` — `deadline` is a `time.monotonic()` value.
  - `make_plan(..., deadline: float | None = None)`; `SearchSummary` gains `kept: str | None = None`, `runs: int = 1`, `second_run_cut: bool = False`.
- Behaviour (the design's items 3–5, decided):
  1. `run(keep, progress)` = `solve_batch(..., keep=keep)` when `batch`, falling back to `solve(problem, "eps", eps, progress, keep=keep)` on `EpsTooFine` (today's `_solve_eps_once` logic moves here).
  2. Progress: `total = 2 * D`. The first run reports `(d, 2D)`; the second `(D + d, 2D)`; when the plan is final after one run, report `(2D, 2D)` once.
  3. First run `keep="cheapest"` (today's search, no cut: the caller's own deadline handling applies as today). If it qualifies → return it (`runs == 1`). A `state_free` `NoFeasibleSchedule` → re-raise at once. A state-dependent one → remember it and go to the second run.
  4. Second run `keep="fittest"`, cut at `deadline`: the check runs on every progress call **before** forwarding progress (an internal exception), so the API's own deadline callback never fires during it; it is also checked before the run starts. Cut → return the first run's result with `second_run_cut=True` (or, if the first run failed, raise its error). A `NoFeasibleSchedule` → the first run's result (or its error). Finished → if the first run failed, the fittest result; otherwise `final_pick` over the two results' `(predicted_seconds, total_cost)` with the rules' `pick_tolerance` (0.0 without rules), ties → the first run's result.
  5. The returned `SearchResult` is the chosen run's, with `meta` replaced: `keep` the chosen run's, `runs` the runs started, `second_run_cut`, `runtime_s` the whole call's wall time, `max_labels` the larger of the finished runs.
  6. `make_plan` calls it for every ε attempt (retries at a finer ε unchanged); `plan_with_deadline` passes its own `deadline` (the one its callback checks).

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_two_runs.py`, on small problems built as `tests/property/test_batch_search.py` builds them, setting `goal_seconds` with `dataclasses.replace`:
  - `test_goal_reached_by_todays_search_runs_once` — goal = the cheapest run's time + 1000 s: `meta.runs == 1`, `meta.keep == "cheapest"`, result equals `solve_batch(p, eps)` (schedule, cost, time).
  - `test_goal_met_exactly_counts_as_reached` — goal = the cheapest run's predicted time exactly: `runs == 1`.
  - `test_goal_missed_runs_both_and_picks_by_the_final_rule` — goal 0: `runs == 2`, result is the faster of `solve_batch(p, eps)` and `solve_batch(p, eps, keep="fittest")` (ties → the cheapest run's).
  - `test_the_fittest_plan_wins_when_only_it_reaches_the_goal` — a goal between the two runs' times (find one on a small instance where the fittest run is faster; assert the precondition): `qualified`, `meta.keep == "fittest"`.
  - `test_progress_only_rises_and_ends_at_its_total` — one-run and two-run cases: fractions non-decreasing, last call `(2D, 2D)`.
  - `test_a_cut_second_run_returns_todays_plan` — `deadline` already past: `runs == 2`, `second_run_cut`, result equals the cheapest run's; and the fittest run never reported progress.
  - `test_a_state_dependent_refusal_of_the_first_run_tries_the_fittest` — monkeypatch the cheapest run to raise a state-dependent `NoFeasibleSchedule`: the result is the fittest run's; when both raise, the cheapest run's exception is raised.
  - `test_a_state_free_refusal_is_raised_without_a_second_run` — a problem refused by `check_state_free_rules`: raises, the fittest run is not called.
  - `test_reference_fallback_on_eps_too_fine` — a monkeypatched `solve_batch` raising `EpsTooFine`: the reference `solve` runs with the same `keep`.
  - `test_plan.py::test_search_summary_reports_the_runs` — a short `make_plan` (the 3-week example): `search_meta.kept in ("fittest", "cheapest")`, `runs in (1, 2)`; a `SearchSummary` JSON without the new fields still validates.
  - `tests/integration/test_training_rules.py::test_a_runner_from_zero_trains_every_full_week` — the profile `{"goal_event_id": "synthetic-marathon", "goal_time_seconds": 12600, "block_start_date": "2027-01-04", "race_date": "2027-04-25", "weekly_hours_ceiling": 15, "gender": "M", "age_group": "30-34", "benchmarks": {"run": {"ten_k_seconds": 2820}}, "recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0}}` at scale 2: every full week before the taper has at least 3 sessions (the spike: 6–7), and the predicted finish is below 13,931.1 s (today's).
  - The worker test: `plan_with_deadline` passes a `deadline` to `make_plan` (monkeypatch `make_plan`; the keyword is a float within 1 s of `time.monotonic() + timeout_s`).
- [ ] **Step 2: Run** them — expect failures.
- [ ] **Step 3: Implement** `two_runs.py`, then wire `make_plan`/`_solve_eps`/`_assemble` (the summary's new fields from `result.meta`) and `plan_with_deadline`.
- [ ] **Step 4: Run the whole suite** `uv run pytest -q`. Plan-level tests that pin numbers of today's ε plans (for example `tests/integration/test_reported_case.py`, `test_training_rules.py`, golden JSON/CSV fixtures) may now fail because plans changed. For each: if it checks a behaviour (trains every sport, a floor on sessions), it must still pass — a failure there is a finding to report, not to weaken; if it pins a measured value of the old plans, replace the value with the new measured one and list each such change in the commit message and the report.
- [ ] **Step 5: Commit** `plan: when today's search misses the goal, a second run keeps the fittest label per box`.

### Task 4: Benchmarks, demo plans and the generated report

**Files:**
- Modify: `benchmarks/eps_gap.py` (ε runs through `solve_eps_two_runs`), `benchmarks/report.py` (its text about ε-mode's rule, if it describes "cheapest per box"), tests in `tests/integration/test_benchmarks.py` / `tests/unit/test_bench_harness.py` that assume the old engine
- Regenerate: `benchmarks/report.md` (full run, about an hour; run it in the background), the web demo plans via `scripts/make_demo_plans.py` (read its docstring for the command and the files it writes)

- [ ] **Step 1:** In `run_case`, replace both `solve_batch(...)` calls with `solve_eps_two_runs(...)` (no deadline). The section-4 text of the report must say the ε rows are the two-run search plans use.
- [ ] **Step 2:** `uv run pytest tests/integration/test_benchmarks.py tests/unit/test_bench_harness.py -q`; then `uv run python -m benchmarks.report --quick --out /tmp/claude-1000/s/767282591789/scratchpad/report-quick.md` succeeds.
- [ ] **Step 3:** Regenerate the demo plans; run `cd web && npm test` (demo fixtures are tested there) and fix only pinned values.
- [ ] **Step 4:** Commit code and demo plans: `benchmarks: the ε gap measures the two-run search; demo plans regenerated`.
- [ ] **Step 5:** Full report: `uv run python -m benchmarks.report --json /tmp/claude-1000/s/767282591789/scratchpad/report.json` (background), then commit `benchmarks/report.md`: `benchmarks: report regenerated with the two-run search`.

### Task 5: Docs and the README

**Files:** `docs/spec.md` (§7.3, §7.5, §7.6 note), `docs/decisions.md` (new section "Fittest per box [PROPOSED — flag in the PR]", entries FB-1…; M3-16 marked mitigated), `api/README.md` ("eps_scale and speed", serverless caps table, measured again with `plan_with_deadline`), `docs/deploying.md` (its timing sentence), `README.md`, `CLAUDE.md` (Status, and the commands' timing notes).

- [ ] **Step 1:** Measure, on this machine, one fresh process per case through `make_plan` at scale 2: the 16-week example, the untrained example, the 0-hour runner, and the four serverless caps 70.3 cases (24 weeks, 20 h, `ironman_70_3`, goals 7:00 and 5:00, recent 1.5/4/3 and 0.5/1/1) through `plan_with_deadline` with the 240 s timeout. Record time, runs, which run was kept, cuts, predicted finish.
- [ ] **Step 2:** Spec and decisions: the keep rule, the two runs, the budgets, the score's table, the measured effect (from the design's table and Step 1).
- [ ] **Step 3:** README: update every number this branch changes (Highlights timings, the 14-day brute-force paragraph — rerun the ε side of it: the example athlete's last 14 days with the ε-gap benchmark's 5 workouts, `solve_eps_two_runs` at scale 2 — and "Status and limits"), and make "Status and limits" readable: one short paragraph per limit, details left to the decision log entries it names. Keep every claim sourced to the report, `api/README.md` or the decision log.
- [ ] **Step 4:** `uv run pytest -q` and `cd web && npm test` pass (docs-only, but some tests read the docs).
- [ ] **Step 5:** Commit `docs: fittest per box — spec, decisions, timings, README`.
