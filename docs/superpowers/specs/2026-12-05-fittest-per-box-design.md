# Fittest per box, then cheapest (ε-mode under-training fix) — design

Date: 2026-12-05. The owner asked for a low-cost fix for ε-mode's under-training, chose this approach ("option B")
after a throwaway spike, and delegated the go-ahead: build it if the spike shows it is clearly better, without
asking again. The spike's quality results were clearly better; its speed missed the stated bar ("a goal-out-of-reach
run takes about the same time as today"), the owner was told so with the numbers, and said "go for it".
This design is also the last engine change before the owner's release, together with a README review.

## Why

ε-mode keeps the **cheapest** label per (week counter, box) (spec §7.3). The goal is checked only at the final pick
(§7.5), so during the search a partial plan that trained and one that rested can share a box, and the rested
(cheaper) one wins (decision M3-16). Symptoms the owner saw or that were measured:

- a running-only plan, 15 h available, 0 recent hours: weeks of 1–3 runs in mid-block (3:52:11 predicted);
- on the owner's 14-day brute-force benchmark the ε plan is 122.8 s slower than the optimum;
- against brute force on the 8-day ε-gap set (33 cases, scale 2), goals just inside reach qualified in 7 of 33 cases,
  and on out-of-reach goals ε lost 43.3 s on average (worst 100.3 s).

## Approaches considered

- **A. Reachability bound (spec §7.6, proposed).** Prune labels whose optimistic time cannot reach the goal. Exact,
  but needs `optimistic_time` for a model with fatigue, ratio limits and week rules, does nothing when the goal is
  out of reach (the common case for ambitious goals), and is a project of its own.
- **B. Two searches: cheapest per box and fittest per box (chosen).** A second run of the same search keeps the
  **fittest** label per box (lowest predicted finish if the race were the next morning), and the final pick
  chooses between the two plans. One extra sort key in the existing search. The spike ran the fittest search
  first; this design runs today's first (see "Order of the runs").
- **C. Keep both the cheapest and the fittest label per box in one search.** Roughly doubles labels in every run,
  and the two kinds of label crowd the same boxes; no measured advantage over B.

## What the spike measured (throwaway code, scale 2, development laptop)

Quality, B against today:

| Test | Today | B |
|---|---|---|
| 8-day set: just-inside goals that qualify (brute force says all do) | 7 / 33 | 33 / 33 |
| 8-day set: time lost on far goals, mean / worst | 43.3 s / 100.3 s | 1.1 s / 15.4 s |
| 8-day set: cases where B is worse / better | – | 0 / 30 |
| 8-day set at scale 1: lost on far goals / just-inside qualified | 34.3 s / 9 of 33 | 1.0 s / 33 of 33 |
| Owner's 14-day block: gap to brute force (scale 2 / scale 1) | 122.8 s / 79.7 s | 54.9 s / 14.1 s |
| 0-hour marathon runner, 15 h ceiling | 13,931.1 s, 1–3-run weeks | 13,525.6 s, 6–7 runs every week |
| 16-week 70.3 example | 19,683.6 s | 19,554.1 s |
| Untrained 70.3 (goal 21,600 s) | 21,767.6 s, not reached | 21,581.5 s, reached |

What did not work: ranking by fitness alone (fatigue ignored) made plans worse; keeping only the fittest run (no
second, cheapest run) gave easy-goal plans 10–79 % more fatigue cost than necessary.

Speed, `make_plan` at scale 2, single runs in a fresh process on the development laptop, which was loaded and
noisy (the same case varied by up to 1.6× between runs). "Today" is the spike's measurement of the current search
(2026-12-05/06), "built" the implementation at commit f33b6db (2026-12-06); the four 24-week cases are the live
site's caps (20 h, `ironman_70_3`) through `plan_with_deadline` with the 240 s timeout:

| Plan | Today | Built | Runs | Predicted, today → built |
|---|---|---|---|---|
| 0-hour marathon runner, 15 h | 0.4 s | 1.2 s | 2 | 13,931.1 → 13,525.6 s |
| 16-week 70.3 example | 5.1 s | 14.9 s | 2 | 19,683.6 → 19,554.1 s |
| Untrained 70.3, goal 6:00 | 4.8–7.7 s | 23.0 s | 2 | 21,767.6 → 21,581.5 s, now reached |
| 24 weeks, goal 7:00, recent 1.5/4/3 h | 15.9 s | 17.7 s | 1 | unchanged, reached |
| 24 weeks, goal 5:00, recent 1.5/4/3 h | 15.4 s | 51.1 s | 2 | 19,516.9 → 19,371.6 s |
| 24 weeks, goal 7:00, recent 0.5/1/1 h | 23.9 s | 20.0 s | 1 | unchanged, reached |
| 24 weeks, goal 5:00, recent 0.5/1/1 h | 23.2 s | 70.0 s | 2 | 19,506.4 → 19,338.6 s |

The extra time is mostly the larger number of surviving labels (fitter labels spread over more boxes), not the
score: scoring only contested boxes saves nothing (99 % of candidates share a box) and a faster table lookup saved
under 10 %.

## Design

1. **The pruning score** *(mine)*. `PhysioModelV1.prune_score(state)` and `prune_score_batch(states)`: the predicted
   finish if the race were the next morning, the same quantity as `race_performance(overnight(state))` (overnight
   decay, fatigue drag, race-day carry-over, transitions) except that each sport's z → time conversion reads a dense
   table (4,001 points over ±`Z_MAX`, built once per model from `z_to_time`, linear interpolation by direct index).
   The scalar and array versions do the same operations in the same order, with no matrix products, so they agree
   bit for bit (tested), and the reference and array searches keep the same labels (decision M4-2). The score only
   ranks labels inside a box; the final pick and the replay check still use `race_performance`.
2. **The search's keep rule.** `solve(problem, "eps", eps, progress, keep=...)` and `solve_batch(..., keep=...)`
   with `keep` `"cheapest"` (default, today's rule) or `"fittest"`: per (week counter, box) the lowest score, ties
   to the lower cost, then the earlier label. Exact mode refuses `keep="fittest"`. `SearchMeta` records `keep`.
3. **Two runs, today's first** *(mine, a change of order from the spike; see "Order of the runs")*. A new
   `solve_eps_two_runs` in `engine/optimiser/search/two_runs.py` runs today's cheapest-per-box search. If its plan
   reaches the goal, that is the plan (one run, today's time, today's plan). Otherwise it runs the fittest search
   and applies the final pick (§7.5, with the rules' tolerance) to the two plans: the fittest plan wins when it
   reaches the goal, or else when it is faster. If the cheapest search raises a `NoFeasibleSchedule` that depends
   on the state, the fittest search runs alone, and if it fails too the cheapest search's error is raised (so
   `make_plan` retries at a finer ε as today); a state-free refusal is raised at once. Progress is reported over
   two runs' worth of days (`total` = 2·D), so it only rises (the web treats a drop as "refining"); with one run it
   jumps to the end when the run finishes.
4. **The second run is best-effort under a deadline** *(mine)*. `make_plan` takes an optional `deadline` (a
   `time.monotonic()` value). If the fittest run reaches it, it stops and the cheapest run's plan is returned: the
   plan today's code would have given. The API's worker passes its own deadline, so no plan times out that does not
   time out today. When the first run was refused (a state-dependent refusal), the fittest run is the only plan and is not cut: the caller's own deadline handling applies, as for any first run (a timeout, which is never cached). A plan whose second run was cut depends on timing, so the API does not cache it. The plan's search summary says which run produced it and whether the second run was cut.
5. **`make_plan`** uses the two runs for every ε plan (CLI, API, live site), keeping today's retries at a finer ε
   and today's batch → reference fallback (`EpsTooFine`) for each run. `SearchSummary` gains `kept`
   (`"fittest"` or `"cheapest"`), `runs` (1 or 2) and `second_run_cut` (bool), with defaults so stored results
   still load; its `runtime_s` is both runs' and `max_labels` the larger.
6. **Benchmarks** measure what plans use: the ε-gap benchmark runs the two-run search; its `eps_reachable` goal uses
   that search's best time. The full report is regenerated, and the demo plans in the web app.
7. **Docs.** Spec §7.3 and §7.5, a new decision group (FB-1…) with the measured effect, M3-16 marked as mitigated
   (not gone: boxes still merge), `api/README.md`'s timings, the README (see below), `CLAUDE.md`'s status.

## Order of the runs *(mine)*

The spike ran the fittest search first and the cheapest one only when the fittest plan reached the goal. On the
live site's slowest inputs that order was too slow for easy goals: a 24-week 70.3 at 20 h with a 7:00 goal took
15.9 s today and 51.1 s with fittest first (35.3 s fittest, 15.6 s cheapest), to return the same plan as today.
Today's search first gives:

- the same plan as fittest-first whenever today's plan misses the goal (on the 8-day set: all 116 such cases);
- when today's plan reaches the goal, today's plan. Fittest-first found a cheaper qualifying plan in 5 of those 82
  cases (0.2 %, 0.2 %, 0.9 %, 3.1 % and 19.9 % less fatigue cost); in the other 77 the two orders agree;
- easy goals at today's speed, and a hard guarantee for the deadline: cutting the second run returns today's plan.

Its price is out-of-reach goals, which pay for both runs (today's plus the fittest).

## README *(the owner's request: "look at the readme again and potentially improve it")*

Update every figure this changes (ε gap, 14-day comparison, timings, the under-training limit) from measured
runs, and make the long "Status and limits" bullets readable: shorter sentences, the detail moved to the decision
log where the README already points.

## Tests

- Score: scalar = array bit for bit on random states; within 0.05 s of `race_performance(overnight(state))`.
- Keep rule: `prune_eps(..., keep="fittest")` keeps the lowest score per box with the stated ties; the array and
  reference searches keep the same labels with `keep="fittest"` (the existing parity tests, parametrised).
- Two runs: today's plan qualifies → one run, today's plan; it does not → both run and the final pick chooses;
  a state-dependent `NoFeasibleSchedule` from the cheapest run → the fittest result; progress never falls and
  ends at its total; the deadline cuts the second run and returns today's plan.
- Against brute force (small blocks): no truth violation (the existing checks, on the two-run search).
- Regression: the 0-hour runner's plan has at least 3 runs in every full week outside the taper.

## Non-goals

The reachability bound (§7.6), phase 2's per-sport rules, a per-plan ε scale, and the benchmark-based starting
minimum the owner raised are not part of this change.
