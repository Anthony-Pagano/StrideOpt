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

## M2 implementation details [PROPOSED — flag in the PR]

| # | Detail | Why |
|---|---|---|
| M2-1 | The config loader with status labels is built in M2, not M3. | Anchors and baselines already need config values; M3 adds its parameters to the same file. |
| M2-2 | Added dependencies: SQLAlchemy 2 (spec §3 proposes it) and PyYAML (spec §6.3 shows a YAML config). | Needed for the events DB and the config file. |
| M2-3 | Quantile curves are interpolated piecewise-linearly in p. A time equal to several consecutive stored quantiles gets the mean of their levels. `minutes_per_z` is a finite difference over z ± 0.1. In `minutes_per_z`, z is first clamped to ±Φ⁻¹(0.99). All three methods reject NaN. A time equal to a tied run at either end of the curve takes the clamp level (0.01 or 0.99), not the mean. | Linear interpolation is monotone and hand-checkable; the tie rule keeps `time_to_z` defined for whole-second transition times. |
| M2-4 | "Specific race or pooled" is decided once per (event, stratum) from the `total` row's n, and every segment then comes from that same source. | Mixing a specific swim curve with a pooled bike curve would make the splits inconsistent. |
| M2-5 | Ingest rebuilds every event type it touches: one call must contain all results for those types. A row with any out-of-bounds segment is dropped whole. A stratum with fewer than 2 finishers is not stored. The CSV header must match the normalised columns exactly. Error messages never echo row contents: a first line that does not start with `event_id` is refused naming only the file, and an unknown event id is shown only if it is slug-shaped. | Only quantiles are stored, so pooling needs all raw rows at once; the header check is the guard against names reaching the DB. |
| M2-6 | The synthetic fixture is generated without a random number generator: evenly spaced lognormal quantiles per stratum, from parameters in a labelled JSON. | Byte-identical on every machine and library version. |
| M2-7 | Catalogue segments have two fields the spec does not list: `recovery_s` (easy recovery after each repeat) and, for bricks, `sport`. Intensity means % of threshold power on the bike and % of threshold speed for run and swim. | Interval sessions and bricks cannot be written without them. |
| M2-8 | Catalogue v1 has 41 time-based workouts. Its placeholder stimulus/load numbers come from one formula, 100 · hours · (intensity/100)² per sport, with leg/upper factors from config. | Keeps 41 × 6 placeholder numbers on one consistent, explainable scale until they are fitted. |
| M2-9 | The "conservativeness factor" for missing benchmarks is a z offset subtracted from the strongest sport's z, not a multiplier. | A multiplier would make below-median athletes look better, not worse. |
| M2-10 | When both 5 km and 10 km times are given, the run threshold comes from the 10 km. A known FTP wins over 20-minute power. | The longer effort is closer to threshold; spec §5.3 already says known FTP wins. |
| M2-11 | Placeholder benchmark → split models: bike uses a flat-course physics model with generic rider values from config; run and swim use a fixed fraction of threshold speed per event type. | Spec §5.3 asks for a placeholder behind a swappable interface. |
| M2-12 | An extrapolated sport also gets an anchor, by inverting the split model. | Without it, that sport's workouts could not show absolute targets. |
| M2-13 | Strata: gender M/F; eleven age groups 18-24, 25-29, …, 65-69, 70+. | Spec §5.1 names the stratum fields but not their values. |
| M2-14 | Segment distances live on the event-type registry in code (70.3: 1900 m, 90 km, 21.0975 km). | They are facts of the event type, not tunable assumptions. |
| M2-15 | New CLI commands: `optimiser events build-fixture --db PATH` and `optimiser profile check --profile PATH --db PATH`. | Lets the data chain be run and inspected before M3 exists. |
| M2-16 | `recent_weekly_hours` is part of the profile, as spec §5.2 proposes. Owner still to confirm. | M3 needs it for the initial state. |
| M2-17 | Catalogue rules beyond the first plan: every number must be finite; a non-rest workout must have stimulus > 0 in each sport it trains and overall load > 0; a brick must contain both a bike and a run segment. | A session that trains and costs nothing could satisfy the one-session-per-week rule for free. |
| M2-18 | A sport's baseline `split_s` is always the curve's split for its z. The split model's own prediction is kept separately as `benchmark_split_s`, and `clamped` flags an athlete outside the curve's 1–99 % range. The baseline finish uses the curve splits. | The model (spec §6.3) predicts through `z_to_time`, so M2's number must be the one M3 reproduces. Open for the owner: spec §5.1's clamp means such an athlete is predicted at the edge of the reference range, not at their benchmark. |
| M2-19 | A pooled curve built from fewer than `events_min_n_pooled` finishers (config, 30) is not served; the lookup fails with "too few finishers". | Spec §5.1 sets a minimum for a specific race but none for the pooled fallback; a two-finisher curve is flat and gives ±2.33 z and a zero slope. |
| M2-20 | `open_db(create=False)` is the read path: it never creates files or tables and refuses a file that is not an events database. `profile check` uses it. | A read command must not modify the file it is pointed at. |
| M2-21 | The exponent of the placeholder load formula lives in config (`catalogue_placeholder.intensity_exponent`). | Spec §0: no modelling constant in code. |

## M3 implementation details [PROPOSED — flag in the PR]

| # | Detail | Why |
|---|---|---|
| M3-1 | A model state is a flat tuple: fitness per sport in scope, then fatigue `overall`, `legs`, and `upper` only when swim is in scope. Fitness is the decayable part, in z units above a per-sport floor. | Spec §6.1's state table; a tuple keeps the search's per-label cost low. |
| M3-2 | Fitness: `f' = λ·f + gain(effective stimulus, f)`, with three selectable gain families (exponential, power, logistic). A config whose curve is steep enough to break monotonicity (max slope > λ) is refused when the model is built. | Spec §6.3 and contract P3: more fitness today must never mean less tomorrow. |
| M3-3 | Fatigue: `fat' = μ·fat + load · relief`, with `relief = 1 / (1 + fatigue_fitness_relief · f̄)` and f̄ the stimulus-weighted fitness in the sports the session trains. | Spec §6.3 writes the load as a function of workout and fitness; this is the simplest form that is monotone in the right direction. |
| M3-4 | Feasibility: each sport's own stimulus must not exceed `base + per_fitness_z · fitness`, and no fatigue component may end the day above its cap. Rest is always feasible. | Spec §6.3 "tolerance / feasibility"; rest must stay available or an over-reached athlete would have no schedule at all. |
| M3-5 | Daily cost = Σ weight · (fatigue / cap)^exponent, from the fatigue after the day. | Spec decision 5 (cost from current fatigue levels); normalising by the cap makes the weights comparable. |
| M3-6 | Race-day z per sport = floor + fitness − Σ penalty · fatigue / cap; the split comes from the event's curve; total adds the transition medians. | Spec §6.3. |
| M3-7 | Initial state: recent weekly hours become a daily stimulus (config rate); initial fitness is the steady state of the fitness equation at that stimulus; the floor is baseline z minus that; initial fatigue is the steady state of the fatigue equation. Recent hours in sports outside the event are ignored. Benchmarks are taken as fresh-state efforts: the model's own day-0 prediction is slower than the baseline by the steady-state fatigue penalty (about 10 minutes for the example athlete). Open for the owner: whether to credit that penalty when setting the floor. | Spec §6.3 "steady-state assumption". Ignoring out-of-scope sports keeps the state to the sports in scope. |
| M3-8 | ε boxes follow spec §7.4. Fitness boxes span the baseline split +5 % … −12 % (config); a state outside that range shares the edge box. | Keeps the box count independent of block length (P4). |
| M3-9 | `eps_scale` multiplies every box width (1 = the spec's sizes; 2 = coarser and faster). | One knob for run time until M4 has measured both. It is not a monotone precision knob: see M3-16. |
| M3-10 | When ε-mode finds no schedule, the plan is retried with `eps_scale` halved, up to `search_eps_retries` times, before reporting failure. Owner-approved default for the open item M1-10. | Finer boxes merge fewer labels, so the label that can still meet the weekly rule is less likely to be dropped. |
| M3-11 | After the search, the winning schedule is replayed through the model. The replay gives the final state for the predicted splits, and the plan is refused if its cost or time differs from what the search reported. | The splits need the final state, which the search does not return; the check costs nothing and catches any inconsistency. |
| M3-12 | `PlanResult` (spec §10.1) is built in the engine now and written by the CLI; it also carries `baseline_finish_seconds`. `model_provenance` lists every config parameter plus one entry for the catalogue. | The CLI `plan` command needs it in M3; the API in M5 will reuse it. |
| M3-13 | Exact mode is only usable on very small problems with this model: continuous states almost never coincide, so dominance prunes little. | Measured in the M3 prototype: a 4-day, 4-workout problem keeps all 256 labels. Spec §8 already says exact mode has no polynomial bound. |
| M3-14 | Performance is not addressed in M3. A two-week block at the spec's ε sizes takes about 20 s in pure Python and a full 16-week block is not yet practical; `eps_scale` is the interim workaround. | Spec §3: optimise hot loops only after profiling, which is M4. |
| M3-15 | The model validates its parameters when it is built: sign and finiteness of every value in scope, and a decay below 1. A wrong shape (a missing key, a number where a mapping is expected) is not converted and surfaces as a Python error. | A config that silently breaks the contract would make the search wrong, not slow. |
| M3-16 | Known limitation, open: ε-mode under-trains and under-qualifies. Keeping the cheapest label per box (spec §7.3) merges a label that trained with one that rested once their fatigue has decayed, and the rested one wins. Measured in the M3 final review against brute force on 8-day blocks: at the spec's ε sizes, 2–43 s of predicted time lost on far goals and 6 of 12 just-reachable goals reported "not qualified"; at `eps_scale` 2, 34–80 s and 11 of 12. On the 3-week example a local search beat ε-mode by at least 116 s at scale 2 and 51 s at scale 3, so a coarser scale is not always worse. | The rule is the spec's (decision 15). Remedies — a second label per box keyed on predicted time, or time-keyed pruning when nothing qualifies — change the search and are for the owner and M4's ε-gap benchmark. |
| M3-17 | `search_eps_retries` must be a non-negative integer; anything else is a `ConfigError`. | A string, a negative or an infinite value would crash, disable or never end the retry. |
| M3-18 | Open, for M7: an athlete whose baseline sits on a flat stretch of the race curve (tied quantiles) cannot be given a model, because a flat curve cannot size an ε box — even for exact mode. | Cannot occur on the synthetic fixture; real results rounded to whole seconds can produce ties at the ends of a thin stratum. |

## M4 implementation details [PROPOSED — flag in the PR]

| # | Detail | Why |
|---|---|---|
| M4-1 | A second ε-mode search, `search/batch.py`, processes each layer as NumPy arrays. It is the same algorithm as `search/dp.py` (spec §7.2–7.5), which stays unchanged as the reference. | Profiling showed the time goes to per-label Python work (58 % in the model step, 28 % in box keys), not to the algorithm. |
| M4-2 | The batch search must reproduce the reference search exactly: the same surviving labels in every layer and the same schedule. Property tests compare the two. | An optimisation that changes answers is a different optimiser. |
| M4-3 | Models opt in to the batch search by providing `step_batch`, `box_index_batch` and `box_count`. `PhysioModelV1` does; `ToyModel` does not and keeps using the reference search. | Keeps the six-method interface of spec §6.1 as the contract; the batch methods are an accelerator, not a requirement. |
| M4-4 | Batch arithmetic reproduces the scalar model's sums. Where the scalar code calls Python 3.12's built-in `sum()` over floats, that is compensated (Neumaier) summation, not a plain left-to-right sum, and the batch code reproduces it elementwise with `_python_sum`; the other operations follow the scalar code operation for operation. So feasibility and fatigue are bit-identical; only `exp` and powers may differ in the last place. NumPy's `exp` agreed bit for bit with `math.exp` on the development machine, but that was observed there and is not guaranteed on every CPU: the property tests comparing the two searches are what hold them together. | Makes M4-2 achievable: a label can only land in a different box if a value sits within rounding of a box edge. |
| M4-5 | Exact mode is not accelerated. | It is only usable on tiny problems (M3-13) and is the verification path. |
| M4-6 | Planning uses the batch search for ε mode whenever the model supports it. The replay check now passes when search and replay agree within a relative 1e-9 or an absolute 1e-6, so it became looser for large values: on a 19,500 s predicted time it allows about 2e-5 s, where before it allowed 1e-6 s. Below 1,000 the absolute 1e-6 still decides. | The batch search's cost and time come from NumPy's `exp` and powers, which may differ in the last place from the scalar `math` results the replay uses, and such differences carry through every later day of the block; a tolerance that scales with the value allows for that. A relative 1e-9 is still far above float64 rounding at these sizes and far below the 0.1 s the benchmark report prints; a larger disagreement still fails the check (pinned by the tolerance-boundary test in `tests/unit/test_plan.py`). |
| M4-7 | Benchmarks run each measurement in a fresh subprocess and record wall time and peak resident memory; a run that exceeds its time limit is reported as timed out. The report is generated, never hand-edited. | Spec §8: no unmeasured claims. Fresh processes keep peak-memory numbers independent. |
| M4-8 | Benchmarks 1–3 (scaling and speed-up) are measured on both models where it makes sense: the ToyModel isolates the search; PhysioModelV1 is what a user runs. | Spec §6.2 says the ToyModel exists to prove the search's scaling. |
| M4-9 | Benchmark 4 (ε gap) has two parts: ε-mode against brute force on small PhysioModelV1 blocks, and ε-mode against exact mode on ToyModel instances. | On PhysioModelV1 exact mode is slower than brute force (measured in benchmark 3), so it cannot serve as the truth there and brute force does; the ToyModel part measures spec §9 item 4 as worded ("ε-mode vs exact mode cost/time gap on medium instances"), at sizes where exact mode is practical. |
| M4-10 | The PhysioModelV1 part of benchmark 4 uses four goal kinds. Three are relative to the athlete's brute-force best time t*: `far` (t* − 600 s: nothing qualifies, so it measures the predicted time ε-mode loses), `just_inside` (t* + 20 s: the best plans qualify, so it shows whether ε-mode still qualifies) and `easy` (t* + 600 s: an easy goal, so it compares cost). `eps_reachable` is ε-mode's own best time at that scale + 5 s, so both engines qualify and it compares cost on a goal ε-mode can meet. | Each kind shows a different way ε-merging can fall short of the optimum: time lost, a missed goal, a higher cost. |
| M4-11 | Benchmark 5 reports a taper as present when the final week's hours are below 0.6 of the peak week's. | A reporting threshold in the benchmark, not a model parameter: spec §9 calls the taper "a model sanity check, not a guarantee". |
| M4-12 | A PhysioModelV1 benchmark instance with K workouts takes rest plus K − 1 workouts round-robin across the catalogue's sports, in catalogue order within each sport; the report prints, for each row, the count per sport the worker recorded. | A prefix of the catalogue (ordered by sport) varied the sport mix together with K: K = 5 and 10 were rest plus bike only. |
| M4-13 | Planning uses the reference search for an ε-mode attempt whose ε is too fine for the batch search's int64 group key (`EpsTooFine`, a `ValueError`); other attempts still use the batch search. | Small `eps_scale` values that worked before M4 must keep working; the reference search keys boxes by tuple and has no such limit. |
