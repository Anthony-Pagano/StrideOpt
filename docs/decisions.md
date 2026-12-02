# Decision log

| # | Decision | Label |
|---|---|---|
| 1 | One full-block schedule; no re-planning in V1 | DECISION |
| 2 | Qualify → min fatigue cost; else closest predicted time; no tolerance | DECISION |
| 3 | Qualify on expressed race-day performance (fatigue counts against performance) | DECISION |
| 4 | Athlete model is Markovian; state equality = all carried-forward quantities | DECISION |
| 5 | Fatigue cost built slot by slot from current fatigue levels | DECISION |
| 6 | One slot per day; rest is a catalogue entry; max one session/day; bricks are single entries | DECISION |
| 7 | Weekly hours ceiling (not session count), calendar weeks, ceiling not target | DECISION |
| 8 | ≥1 session per full calendar week | DECISION |
| 9 | Detraining included; one exponential time scale per sport in V1 | DECISION / EVIDENCE (form) |
| 10 | Fitness in state; drives diminishing returns and tolerance | DECISION |
| 11 | Separate swim/bike/run fitness with partial transfer matrix | DECISION / EVIDENCE (direction) |
| 12 | Missing benchmarks extrapolated from strongest sport, conservatively | DECISION / ASSUMPTION |
| 13 | Total predicted time = Σ per-sport splits from DB quantiles + transitions | DECISION |
| 14 | Fatigue dims: overall, legs, upper (upper on coarse grid) | DECISION |
| 15 | ε-dominance with exact values; exact mode for verification; ε sizes in §7.4 | DECISION |
| 16 | Engine library + FastAPI + React; CLI for tests/benchmarks | DECISION |
| 17 | Events DB of specific races grouped by type; empirical quantiles; pooled fallback | DECISION |
| 18 | Anchors: FTP, threshold pace, CSS; onboarding benchmarks as in §5.2 | DECISION |
| 19 | Pluggable model interface; ToyModel + config-driven PhysioModelV1 with status labels | DECISION |
| 20 | Catalogue stores stimulus; model computes gain | DECISION |
| 21 | Events DB populated by scraping public race results (per-source adapters, names dropped, terms checked) | DECISION |

## M1 implementation details [PROPOSED — flag in the PR]

| # | Detail | Why |
|---|---|---|
| M1-1 | The DP owns the weekly-minutes counter. The model's `State` holds only the model's own quantities; labels are grouped by counter value before `dominates` / `box_key` are called. | Keeps the hard constraint exact and out of every model implementation. "Same discrete part" in P3 holds by construction. |
| M1-2 | "A week has a session" means the week's minutes are > 0. Non-rest workouts must therefore last ≥ 15 min. | Lets the exact counter double as the session check; no extra state. |
| M1-3 | Tie-break: qualifiers by (cost, time); non-qualifiers by (time, cost); then first found in generation order (parent order, then catalogue order). | Deterministic, and cheaper than comparing whole sequences. |
| M1-4 | No feasible schedule at all → `NoFeasibleSchedule` error. | Spec §2 covers "none qualifies" but not "none is feasible". |
| M1-5 | A ceiling that is not a multiple of 15 min is rounded down to 15-min units. | All durations are multiples of 15, so the remainder is unusable anyway. |
| M1-6 | ToyModel: integer-friendly linear decay clamped at 0, fitness capped at `fitness_cap`. | Clamp + cap keep ranges fixed (P4) and keep toy states exact in floating point. |
| M1-7 | M1 CLI command is `optimiser solve-toy --instance …`. `optimiser plan --profile …` arrives with M2/M3, when profiles exist. | Spec §3's `plan` command needs the profile and events DB. |
| M1-8 | Tooling: uv, hatchling, single root `pyproject.toml`. | Spec §3 names Python 3.12 but no packaging tool. |
| M1-9 | Model contract additions the search relies on: `overnight` is monotone (`dominates(a, b)` ⇒ `dominates(overnight(a), overnight(b))`), `dominates` is reflexive, step cost is finite. Documented on `AthleteModel`; checked by the contract property tests. Proposed as an amendment to spec §6.1 P3. | Exact final selection (§7.5) applies `overnight` after pruning, so pruning is only exact if dominance survives it. |
| M1-10 | Known limitation, open: ε-mode can report "no schedule found" when exact mode finds one, because keeping the cheapest label per box can drop the only label able to meet the one-session-per-full-week rule. M1 reports this honestly in the error message and pins a regression test; the remedy (retry with finer ε or exact mode, or keep a second label per box) is an owner decision for spec §7.3 / §8. | Found in the M1 final review: 9 of ~7,800 random ε runs. |
| M1-11 | The CLI rejects negative toy parameters, NaN/infinite numbers, and zero-minute workouts that carry gain or load. | Negative values break P3 (and so exact pruning) silently; the zero-minute rule enforces M1-2. |
