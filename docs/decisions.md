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
