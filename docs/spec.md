# Endurance Training Optimiser — V1 Specification

Status: ready for implementation. Audience: Claude Code (and the project owner, who must be able to understand and defend every part).

---

## 0. How to read this spec

Every modelling choice is labelled:

| Label | Meaning |
|---|---|
| **[DECISION]** | Design decision made by the project owner. Do not change without asking. |
| **[PROPOSED]** | Detail filled in while writing this spec, not yet discussed with the owner. Implement as written, but flag it in the PR description. |
| **[ASSUMPTION]** | Modelling assumption to be tested. Must be a config value or swappable function, never hard-coded. |
| **[EVIDENCE]** | Form supported by published work. Parameter values still need fitting. |

**Hard rule:** no physiological constant may be hard-coded. Every one lives in `config/physio_v1.yaml` with a `status` and `source` field (§6.3).

---

## 1. Product scope (V1)

The user picks a goal event and goal time. The system generates **one schedule for the entire training block**: for each day, either rest or one workout with its structure, duration and absolute targets (pace / power / effort). [DECISION]

V1 does **not** include: wearables, activity tracking, re-planning after missed sessions, athlete fatigue self-reports, or per-workout explanations. [DECISION]

Supported sports: swim, bike, run, and any combination (first real use case: Ironman 70.3). [DECISION]

---

## 2. What "optimal" means [DECISION]

Each candidate schedule gets:
1. **Predicted finish time** on race day — the performance the athlete can *express* on the day, after race-day fatigue (not the fitness they have built).
2. **Fatigue cost** — accumulated slot by slot over the block (§6.2).

Ranking:

| Situation | Return |
|---|---|
| ≥1 feasible schedule has predicted time ≤ goal | The qualifying schedule with the **lowest fatigue cost** |
| None qualifies | Report "no qualifying schedule found" and return the schedule with the **best predicted time**; ties → lower cost. This is the production pick (`pick_tolerance` 0, decision TL-10). The mechanism (§7.5): with `pick_tolerance` > 0, the **lowest-cost** schedule among those within that tolerance of the best predicted time; phase 2 of the training-load rules restores 1 % once per-sport session minimums exist |
| Exact ties | Any one (deterministic tie-break, e.g. lowest workout-id sequence) |

No percentage tolerance on the goal itself (`pick_tolerance` of §7.5, 0 in production, applies only when nothing qualifies). Example: goal 7:00 → a lower-cost 6:58 beats a higher-cost 6:45. If best options are 7:02 and 7:05, return 7:02.

**Weekly ceiling consequence:** because cost is minimised, the optimiser may use fewer hours than the ceiling. The UI must say "uses X of your Y available hours" so light weeks don't look like bugs.

---

## 3. Architecture

```
web/  (React + TypeScript)  ──HTTP──>  api/  (FastAPI)  ──calls──>  engine/  (Python library)
                                                                          ^
cli/  (thin wrapper, used by tests & benchmarks) ─────────────────────────┘
```

- **engine** — all logic: athlete model interface + implementations, search, events DB access, catalogue. No HTTP, no file-format concerns beyond loading config/catalogue. [DECISION: library + FastAPI + React; CLI kept for tests/benchmarks]
- **api** — FastAPI wrapper; runs plan generation as a background job.
- **web** — onboarding, progress, plan view.
- **cli** — `optimiser plan --profile me.json --out plan.json|csv`.

Language/tooling [PROPOSED]: Python 3.12, NumPy, pydantic for schemas, SQLite (SQLAlchemy) for the events DB and job store, pytest + hypothesis for tests. Frontend: Vite + React + TypeScript. Optimise hot loops (numba or Rust) **only after** profiling.

### Repository layout [PROPOSED]

```
engine/optimiser/
  model/        interface.py, toy.py, physio_v1.py
  search/       dp.py, brute_force.py, labels.py
  events/       db.py, quantiles.py, ingest.py
  catalogue/    schema.py, catalogue_v1.json
  profile/      schema.py, baseline.py
  config/       physio_v1.yaml
api/            main.py, jobs.py
web/            (Vite React app)
cli/            main.py
tests/          unit/, property/, integration/
benchmarks/     scaling.py, speedup.py, eps_gap.py, report.md
docs/           decisions.md (copy of §11), spec.md (this file)
```

---

## 4. Time structure

- **One slot per calendar day** from block start to the day before race day. D = number of days. [DECISION]
- Each slot holds **rest or exactly one workout**. A brick (bike → run) is a single catalogue entry. [DECISION]
- **Weekly hours ceiling**, counted per **calendar week (Mon–Sun)**. It is a ceiling, not a target. [DECISION]
- **At least one session per calendar week** (cheap detraining safety net). [DECISION] Applies to full weeks only; a partial first/last week is exempt. [PROPOSED]
- **Week rules** (training-load rules, §7.2.1): a weekly minimum, taper caps and late long-session caps, applied by the search when the problem carries them; every plan `make_plan` makes carries them. [PROPOSED]
- Race day is not a slot. After the last slot, apply one overnight step (decay/recovery, no workout) and evaluate `race_performance` on that state. [PROPOSED]

---

## 5. Data

### 5.1 Events database [DECISION]

One database for all supported events. Stores **empirical quantiles**, not mean/SD (race times are skewed). Specific races are stored, grouped by event type.

```
Event
  id, name, event_type (ironman_70_3 | marathon | half_marathon | 10k | ...),
  location, course_notes

EventDistribution
  event_id  (nullable)           -- specific race
  event_type                     -- always set; rows with event_id NULL are pooled
  segment   total | swim | t1 | bike | t2 | run      (single-sport events: total only)
  gender, age_group              -- stratum
  quantiles  JSON: time_seconds at p = 0.01, 0.02, ..., 0.99
  n, source, years
```

Lookup rule: use the specific race's distribution if `n ≥ min_n` for the athlete's stratum, else the pooled event-type distribution. `min_n` is config. [PROPOSED default: 200]

`quantiles.py` must provide, per (distribution):
- `time_to_z(t)`: p = fraction faster → **performance percentile = 1 − p** so faster = higher; z = Φ⁻¹(percentile). Monotone interpolation between stored quantiles; clamp to [0.01, 0.99].
- `z_to_time(z)`: inverse.
- `minutes_per_z(z)`: local slope (used to size ε boxes, §7.4).

**Data acquisition: scraping publicly available race results** [DECISION]. Pipeline:

```
scrapers/<source>.py  ->  normalised results CSV  ->  ingest.py  ->  EventDistribution quantiles
```

- **One adapter per results source** (`engine/optimiser/events/scrapers/`), each outputting the same normalised CSV: `event_id, year, gender, age_group, swim_s, t1_s, bike_s, t2_s, run_s, total_s, status (finisher|dnf|dsq)`. Adding a source never touches `ingest.py`.
- **Before building any adapter:** check that source's terms of use and `robots.txt`. If they prohibit scraping, don't build that adapter; use an official export or API instead, or ask the provider. Record the outcome in the adapter's docstring.
- **Polite scraping:** identify the client in the User-Agent, rate-limit requests (config, default ≥ 2 s between them), cache raw pages locally so reruns don't re-fetch, and never bypass logins, CAPTCHAs or paywalls.
- **Minimise personal data:** results pages carry names. Adapters must **drop names and bib numbers at parse time** and never write them to disk or the DB. Only the fields above are kept. Only quantiles are served to the app.
- `ingest.py` excludes DNF/DSQ rows from the time distributions (their count is stored as metadata), drops impossible segment times using configurable bounds, and computes quantiles per stratum.

For development before any adapter exists, ship a clearly labelled **synthetic fixture** (`source: "synthetic fixture — not real data"`) for one 70.3 race and one marathon.

### 5.2 Athlete profile (onboarding input)

```
Profile
  goal_event_id, goal_time_seconds
  block_start_date, race_date
  weekly_hours_ceiling            -- [DECISION]
  gender, age_group               -- for the DB stratum
  benchmarks:                     -- [DECISION] anchors; each optional
    bike:  ftp_watts | twenty_min_power_watts
    run:   five_k_seconds | ten_k_seconds
    swim:  css_400_seconds + css_200_seconds
  recent_weekly_hours: {swim, bike, run}   -- [PROPOSED] see below
```

Sports in scope = sports of the goal event. Benchmarks are only required for sports in scope.

**Missing benchmarks [DECISION + ASSUMPTION]:** extrapolate from the athlete's strongest sport (highest z), conservatively. Conservativeness factor is config (`status: assumption`). Real benchmarks always override extrapolation.

**Missing benchmarks and recent training [PROPOSED — owner should confirm]:** the extrapolation moves toward a beginner's level as the athlete's recent hours in that sport fall short of the event's reference hours for it (§6.3). With `S` = the strongest sport's z less the conservativeness factor, `B` = `beginner_z` + the sport's reference fitness, and `shortfall` = max(0, 1 − recent weekly hours in the sport / its reference weekly hours) (0 when those reference hours are 0), the sport's potential z is `S − shortfall · max(0, S − B)`, then limited to the range of the event's curve (1–99 %, §5.1). The shortfall is linear in the sport's own hours; training in other sports gives it no credit (it still raises the sport's fitness through transfer). At or above the reference hours the potential is `S`. With 0 recent hours in the sport it is `B`, so the athlete starts at `beginner_z`, plus any fitness other sports transfer to it, before race-day carry-over; when `S` is below `B` it stays `S` at any volume. A sport with no benchmark is still estimated from the strongest sport once the athlete trains it, so entering a real benchmark is the remedy (measured figures: decision RS-3). `beginner_z` is config (`status: assumption`). The sport is still flagged extrapolated. Details and reasoning: `docs/superpowers/specs/2026-12-03-realistic-starting-estimate-design.md`, section 3.

**`recent_weekly_hours` [PROPOSED — owner should confirm]:** needed to set initial fitness (how much of current ability is decayable) and initial tolerance. Without it the model cannot distinguish a currently-trained athlete from a detrained one with the same benchmark.

### 5.3 Anchors [DECISION]

| Sport | Anchor | From |
|---|---|---|
| Bike | FTP (W) | known FTP, or 0.95 × 20-min power [ASSUMPTION, config] |
| Run | Threshold pace | 5 km or 10 km time via a configurable conversion [ASSUMPTION] |
| Swim | CSS | (400 − 200 m) / (t400 − t200) [EVIDENCE: standard CSS formula] |

Anchors do two jobs: (1) turn relative workout intensities into absolute targets for display; (2) feed the **benchmark → event-split z** conversion (`profile/baseline.py`), which is an [ASSUMPTION] interface with a placeholder implementation (e.g. FTP → predicted 70.3 bike split via a configurable sustainable-%FTP and speed model; run threshold → off-the-bike half-marathon pace via a configurable factor).

### 5.4 Workout catalogue [DECISION: catalogue of complete workouts]

```
Workout
  id, name
  sport:        swim | bike | run | brick | rest
  segments:     [ { duration_s | distance_m, intensity_pct_threshold, repeats } ]
  total_duration_min      -- multiple of 15
  stimulus:     { swim, bike, run }        -- input to fitness response
  fatigue_load: { overall, legs, upper }   -- input to fatigue state
```

- Intensities are **relative to the athlete's anchor**. [DECISION] Same relative workout ⇒ same stimulus for every athlete. [ASSUMPTION — agreed by owner]
- The catalogue stores **stimulus, not gain**. Gain is computed by the model from stimulus and current fitness (diminishing returns). [DECISION]
- A workout is all-or-nothing: if the model predicts it cannot be completed as prescribed in that state, it is infeasible in that slot. Designed easier final intervals are part of the entry. [DECISION]
- `rest` is a catalogue entry with zero duration, stimulus and load.
- V1 catalogue [PROPOSED]: ~40 entries spread across sports and intensities (easy, endurance, tempo, threshold, VO2 intervals, long sessions, bricks). All stimulus/load numbers are `status: assumption` placeholders.

---

## 6. Athlete model

### 6.1 Interface [DECISION]

```python
class AthleteModel(Protocol):
    def initial_state(self, profile, event) -> State
    def step(self, state, day: date, workout) -> StepResult   # feasible, next_state, cost
    def overnight(self, state) -> State                       # decay only (race morning)
    def race_performance(self, state, event, stratum) -> float  # predicted finish seconds
    def dominates(self, a: State, b: State) -> bool
    def box_key(self, state, eps) -> tuple
```

`State` = continuous vector + discrete part:

| Component | Kind | Notes |
|---|---|---|
| fitness_swim, fitness_bike, fitness_run | continuous | only sports in scope; z units above floor |
| fatigue_overall, fatigue_legs, fatigue_upper | continuous | `upper` only if swim in scope |
| week_minutes_used | discrete | 15-min units, exact (it is a hard constraint) |

Day-of-week / week index is implied by the DP layer, not stored.

The optimiser treats `State` as opaque except via `dominates`, `box_key`, and the discrete part for the weekly counter.

**Contract properties (must hold for any implementation; enforced by property tests §9):**

- **P1 Markov:** `step` depends only on (state, day, workout). No access to history.
- **P2 Non-negative cost:** `cost ≥ 0`.
- **P3 Monotonicity:** if `dominates(a, b)` (a has ≥ fitness and ≤ fatigue in every component, same discrete part), then for every workout w:
  - `feasible(b, w) ⇒ feasible(a, w)`
  - `dominates(next(a, w), next(b, w))` (or equal)
  - `cost(a, w) ≤ cost(b, w)`
  - `race_performance(a) ≤ race_performance(b)` (no slower)
- **P4 Fixed ranges:** the ranges used by `box_key` do not depend on block length D.

P3 is what makes dominance pruning exact. It constrains the physiology, e.g. the fitness update `f' = λ·f + g(stimulus, f)` must be non-decreasing in f, so diminishing returns must satisfy ∂g/∂f ≥ −λ.

### 6.2 ToyModel [DECISION]

Hand-checkable rules, no physiology claims. Purpose: prove the search (exactness, scaling). Example: one fitness, one fatigue, linear decay, feasibility = fatigue + load ≤ cap, cost = fatigue after workout. Must satisfy P1–P4.

### 6.3 PhysioModelV1 [DECISION on structure; values are ASSUMPTION]

Per sport s in scope, per day:

```
fitness_s' = e^(−1/τ_fit) · fitness_s  +  g(Σ_t T[t→s] · stimulus_t , fitness_s)
fatigue_c' = e^(−1/τ_c)   · fatigue_c  +  load_c(workout, fitness)         c ∈ {overall, legs, upper}
```

- **Fitness decay:** one exponential time scale per sport. [EVIDENCE: Banister impulse-response; τ value is ASSUMPTION] Two-time-scale decay is a V2 experiment (adds dimensions).
- **Diminishing returns** `g`: gain shrinks as fitness rises. Family selectable in config: exponential | power | logistic. [ASSUMPTION; published candidates] Must satisfy P3.
- **Transfer matrix T:** partial cross-sport transfer, e.g. bike→run partial, swim≈0 to/from others. [EVIDENCE for direction (swim highly specific; cycling→running transfer in triathletes); magnitudes ASSUMPTION]
- **Tolerance / feasibility:** a workout is infeasible if its demand exceeds what current fitness supports, or if the relevant fatigue components plus its load exceed thresholds, or if it breaks the acute:chronic limit (below). [ASSUMPTION]
- **Cost per slot:** a function of the fatigue state after the step (fatigue *experienced*, not the sum of workout loads), plus the acute:chronic soft cost (below). [DECISION: slot-by-slot, from current fatigue; exact function ASSUMPTION]
- **race_performance:** for each sport, `z_s = z_floor_s + fitness_s − penalty_s(fatigue)`; `split_s = z_to_time(z_s)` from the event's segment distribution; total = Σ splits + T1 + T2 (transitions from the DB median of the stratum [PROPOSED]). [DECISION: qualify on total predicted time, after race-day fatigue]
- **Initial state:** from benchmarks → potential z per sport (§5.2 for a sport with no benchmark); decayable `fitness_0` is the steady state at `recent_weekly_hours` (steady-state assumption), and `z_floor` is the potential z minus the larger of `fitness_0` and the reference fitness (next bullet). Initial fatigue = steady-state for recent volume. [ASSUMPTION]
- **Floor at the reference volume:** `reference_weekly_hours` gives, per event type, the weekly hours per sport at which the benchmark → split conversion (§5.3) is taken to hold. `F_ref_s` is the steady-state fitness at those hours and `F_now_s` the steady-state fitness at `recent_weekly_hours` (transfer included; `F_now_s` is `fitness_0`). The benchmark's z is the athlete's potential, and `z_floor_s = potential_s − max(F_now_s, F_ref_s)`: an athlete below the reference volume starts `F_ref_s − F_now_s` below their potential and earns it back as fitness rises; at or above it the floor is unchanged. An event type with no entry, or a sport missing from its entry, is a configuration error. [PROPOSED; values ASSUMPTION — `docs/superpowers/specs/2026-12-03-realistic-starting-estimate-design.md`, sections 1–2]
- **Race-day carry-over:** in `race_performance` each sport also loses `Σ over earlier sports t of race_carryover_z[t][s] · max(0, 1 − fitness_t / F_ref_t)`, from the fitness in the race-day state. An athlete at or above reference fitness in the earlier sport loses nothing, so for a trained athlete the 70.3 run conversion factor, which is already an off-the-bike pace (§5.3), stays the only brick effect. It falls as fitness rises, so P3 holds. Single-sport events have none; a carry-over from a sport whose `F_ref` is 0 is a configuration error. [PROPOSED; values ASSUMPTION — same design document, section 4]
- **Chronic load:** the training that would sustain a state's fitness. Per sport the steady state `f·(1 − λ) = g(E, f)` is inverted to the effective daily stimulus `E = f·(1 − λ) / g(1, f)` (0 at f = 0), and the transfer matrix is solved for each sport's own daily stimulus `d` (`E_s = Σ_t T[t→s] · d_t`). Where the solution needs negative training in one sport of a coupled pair (its fitness is below what its partner's training gives it through transfer), that sport's own stimulus is 0 and the partner sustains its own fitness alone. **Chronic weekly minutes** = `Σ_s d_s · 7 · 60 / chronic_stimulus_per_hour_s`. Both are non-decreasing in every fitness. Transfer between more than two sports in scope, a transfer diagonal of 0, or a transfer under which the chronic minutes or a component's steady fatigue would fall as fitness rises is a configuration error. [PROPOSED; rates ASSUMPTION — `docs/superpowers/specs/2026-12-04-training-load-rules-design.md` (Units); decisions TL-1, TL-2]
- **Acute:chronic ratio:** for each fatigue component c, `ratio_c = fatigue_c' / max(F_c, acwr_floor_c)`, where `fatigue_c'` is the fatigue after the step and `F_c` the steady-state fatigue of the chronic load of the state before it: `F_c = Σ_t k_c,t · d̃_t / (1 − e^(−1/τ_c))`, with `k` the recent-training component factors and `d̃` the own stimulus solved, as above, from each sport's effective stimulus divided by `1 + relief · fitness_s`. A workout is infeasible if any `ratio_c > acwr_max` (1.5); rest is always feasible. The cost per slot gains `acwr_cost_weight · Σ_c max(0, ratio_c − acwr_soft)²` (soft 1.3), on rest days too. `F_c` is non-decreasing in every fitness and `fatigue_c'` is non-increasing in fitness and non-decreasing in fatigue, so P3 holds. [PROPOSED; thresholds ASSUMPTION from team-sport injury studies — same design, rule 2; decisions TL-3, TL-4]

Config file format:

```yaml
fitness_tau_days:
  value: 42
  status: assumption            # decision | assumption | evidence
  source: "Banister-style common default; not validated for this athlete"
```

The plan output includes a `model_provenance` section listing every parameter with its status.

---

## 7. Search

### 7.1 Formulation

Layered dynamic programming over days 0…D−1. A **label** is (state, cost, backpointer). Layer d holds labels for states reachable after day d.

### 7.2 Transition

For each label in layer d, for each workout w in the catalogue (filtered to sports in scope), these checks run in this order; the first that fails skips the pair. Steps marked *(week rules)* apply only when the problem carries week rules (§7.2.1); without them the search is exactly steps 2, 4, 5 and the Sunday part of 6.

1. **Session cap** *(week rules)*: if day d has a session cap for w's sport (`w.sport`; a brick uses its own entry) and `w.duration > cap` → skip.
2. **Ceiling:** if `week_minutes_used + w.duration > ceiling` → skip.
3. **Week cap** *(week rules)*: if day d has a week-cap fraction f, w's duration is above 0, and `week_minutes_used + w.duration > max(f · model.chronic_weekly_minutes(state), minimum, floor)` → skip, where `minimum` is the week's minimum in minutes (`15 · min_week_units[Monday of day d's week]`, 0 when absent) and `floor` the week's cap floor (`15 · week_cap_floor_units[Monday]`, 0 when absent; `WeekRules.cap_floor_minutes` gives the larger of the two). `state` is the label's state, **before** the step; the comparison is in minutes (`15 · units` against the float cap, compared exactly). Rest adds no minutes and is never checked. The cap never falls below the week's minimum, so a detrained state, whose chronic minutes are low, can still meet the minimum (subject to the ceiling, the model and the catalogue's durations), nor below the floor, so it always has room for one session (decisions TL-11 and TL-13).
4. `r = model.step(state, day_d, w)`; if not feasible → skip.
5. New label: (r.next_state with updated week_minutes_used, cost + r.cost, backpointer → (d, label_id, w.id)).
6. **Weekly minimum and week close:**
   - *(week rules)* on every day d, drop the new labels with `week_minutes_used < 15 · need[d]`, where `need[d]` is the minimum of day d's week less the most the week's later days can add: on each, the longest workout its session caps and the ceiling allow (`needed_week_units`). On the day that closes the week (its Sunday, or d = D−1, the block's last day, which closes the final partial week) `need[d]` is the week's minimum itself (`min_week_units[Monday of day d's week]`; a week with no entry has minimum 0), so this is the check at the week's close. A label below `need[d]` can never reach the minimum, and `need[d]` depends only on the day, so every label with the same day and counter is below it too: dropping it on day d rather than at the week's close changes no other label's pruning, in either mode, and the result is the same (decision TL-17);
   - on a Sunday that closes a full week (its Monday is a slot, d ≥ 6), drop labels with `week_minutes_used == 0`;
   - on a Sunday, reset the counter to 0.

Insert new labels into layer d+1 using the pruning rule of the active mode (§7.3).

**Before the first day**, every search (exact, ε, the array search) checks the rules that refuse every schedule whatever the states along it (`check_state_free_rules`): a day on which no workout passes the session caps, or the ceiling on its own; a full week in which no day allows a session that is not rest (the one-session rule); a week whose minimum is above what its days can add at most (the same longest workouts as `need`, within the ceiling). It names the first such rule in day order, says that no ε and no mode changes it, and marks the exception `state_free`, so `make_plan` does not retry (decision TL-16). Only the session caps, the ceiling and the catalogue's durations are used, so the brute force, which does not run the check, finds no schedule either (a property test).

If a layer is empty, the search raises `NoFeasibleSchedule` naming the rule that removed the last candidates: the first of steps 1–4 that no (label, workout) pair passed, or else the step-6 check that dropped the last labels (the weekly minimum, on the day it went out of reach, noting when the week cap refused a workout in that week, or the one-session rule), with the week's Monday. The one-session rule's message also notes when the week cap refused a workout in that week. ε-mode adds that ε merging may have caused it (§7.3), except when the rule was the session cap, whose refusals do not depend on the state, or the one-session rule in the block's first week, where every mode has only the partial plan that rests from the start: then no ε and no mode changes the outcome, the message says so, and `make_plan` does not retry at a finer ε (`NoFeasibleSchedule.rule` carries the rule, `NoFeasibleSchedule.first_week` whether the layer is in the block's first week, and `NoFeasibleSchedule.state_free` whether no ε and no mode changes it; decisions TL-14 and TL-16). Brute force names, for each schedule or partial schedule it refused, the first rule that refused it (as a set over all of them).

#### 7.2.1 Week rules [PROPOSED; design `docs/superpowers/specs/2026-12-04-training-load-rules-design.md`, rules 1, 3, 4 and 5]

`SearchProblem.rules` is `None` (no week rules: the search of M1–M7, unchanged) or a `WeekRules`, all of whose per-day and per-week data the caller precomputes from config and the profile:

| Field | Meaning | Checked |
|---|---|---|
| `min_week_units` | per calendar week, keyed by its Monday: the minimum total in 15-min units (absent: 0) | every day, against what the week's later days can add, and so at the week's close (step 6) |
| `week_cap_fraction` | per day: `None` or the fraction f of the chronic weekly minutes of the state the week's total may not exceed (the cap is never below the week's minimum or its floor, step 3) | when a workout adds minutes (step 3) |
| `week_cap_floor_units` | per calendar week, keyed by its Monday: the least the week cap can be, in 15-min units (absent: 0) | with the week cap (step 3) |
| `session_cap_minutes` | per day: `None` or a cap on a session's duration per sport (`run`, `bike`, `swim`, `brick`) | before anything else (step 1) |
| `pick_tolerance` | relative tolerance of the final pick when no plan reaches the goal (0; phase 2 restores 0.01) | final selection (§7.5) |

**Exactness.** Exact mode compares only labels with the same `week_minutes_used` (§7.3), and a label that dominates another is at least as fit. The week cap is an upper limit that rises with fitness (`chronic_weekly_minutes` is non-decreasing in every fitness, §6.3, and the maximum of a non-decreasing function and constants is non-decreasing; the minimum and the floor are constants of the problem), so whatever the dominated label may add, the dominating one may too; the minimum and the session cap depend only on the calendar and the profile, never on the state. So dominance stays exact (design, "the principle that keeps the search exact"), and the brute force checks it on small instances.

**What the caller fills in** (`build_problem(inputs, model, config)` in `planning/plan.py`, through `week_rules`; every number is in config with its status and source, decisions TL-6 and TL-7):

- **Recent weekly minutes** are the questionnaire's recent weekly hours **in the event's sports** × 60 (a marathon counts only running). [PROPOSED]
- **Consistency minimum:** every full calendar week (all seven days are slots) outside the taper: `consistency_min_fraction` (67 %) of the athlete's recent weekly minutes, capped at the ceiling; 0 below `beginner_floor_weekly_hours` (2) of recent hours. Partial weeks outside the taper have none (the one-session rule already exempts them).
- **Reachable minimums:** each week's minimum is the smallest total, in 15-min units, that one catalogue session a day (rest included) over the week's slots can make, after that day's session caps, at or above the computed value; it is never above the ceiling × share (the week's block days ÷ 7), and if no total reaches the value within that cap it is the largest total that fits. So a minimum never asks for a total the catalogue cannot make (the ceiling, the model's limits and the week cap aside). **Within reach of the start:** a forward pass from the initial state then lowers the first weeks' minimums to totals a feasible schedule reaches (one cheapest partial week per weekly total, every workout the day's session cap and the ceiling allow, the model's feasibility; a week it cannot fill gets the largest total it reached below the minimum, in a taper week one equal to it), continuing from the cheapest week that meets the minimum and stopping after the first week whose minimum stood (decision TL-9). It depends only on the profile, so the minimums stay one constant per problem. A minimum of 0 is left out. [PROPOSED]
- **Taper weeks**, from the event type's number of taper steps (`taper_steps`: marathon 2, 70.3 2, half marathon 1, 10 km 1). A calendar week's *block days* are its days in the block (before race day); its *share* is its block days ÷ 7.
  - The **race step** is the last calendar week with at least 4 block days, together with any later calendar week with 1–3 block days (the few days before a Tuesday, Wednesday or Thursday race). Each of its weeks gets week cap 0.50 × share (`taper_cap_fraction.race_step`) and minimum 0.40 × recent weekly minutes × share (`taper_min_fraction`), except a week of race eve alone (below).
  - With 2 steps, the calendar week before the race step is the **step-down** week: week cap 0.80 × share (`taper_cap_fraction.step_down`), minimum 0.40 × recent weekly minutes × share. With 1 step there is none. (`taper_weeks(start_date, race_day, steps)` lists them; more steps add step-down weeks further back.)
  - A taper week the block starts partway through counts only its block days in its share; if no week has 4 block days (a block of a few days), every week of the block is in the race step. [PROPOSED]
  - Every minimum is capped at the ceiling. **Race eve is never forced:** a taper week whose only block day is race eve (the Monday before a Tuesday race, or a 1-day block) has no minimum, for every athlete (the 40 % minimum included); the optimiser may still schedule a session there, under the week's cap and its floor, where it predicts a gain (the owner's decisions of 2026-12-05, decisions TL-13 and TL-15). Below the beginner floor the fraction is not used: every other taper week instead has a minimum of its cap floor (below), one shortest session, capped at the ceiling × share like the others and lowered by the forward pass like them (the owner's decision of 2026-12-05, decision TL-15). A 1-day taper week that is not race eve (the Sunday a block starts on) keeps its minimum, above the floor and below it (the coordinator's ruling of 2026-12-05 on the owner's rule, TL-13). [DECISION] Keeping no minimum below the floor in weeks outside the taper is this spec's. [PROPOSED] The week cap's fraction is set on every slot of the week, and step 3 keeps the cap at or above the minimum.
  - **Cap floor:** every taper week's cap floor is the shortest non-rest session of the problem's catalogue that one of the week's days allows (after that day's session caps), not pro rata: one session, whatever the athlete's fitness, so an athlete with little or no fitness in the race's sports still has room to train in a capped week (the owner's decision, confirmed 2026-12-05; decision TL-11). [DECISION]
- **Late sessions:** on the final `late_session_days` slots (10), a per-sport session cap by event type (`late_session_cap_minutes`, a coaching convention: 70.3 swim 60, bike 120, run 75, brick 90; marathon run 90; half marathon run 75; 10 km run 60). The caps apply to every athlete, beginners included, as do the taper's week caps.
- **Final pick:** `pick_tolerance` 0 (§7.5): the best predicted time, ties → lower cost, as before the rules. The owner's decision of 2026-12-05 (TL-10): at 0.01 the pick dropped whole sports in the triathlon cases (the reported untrained 70.3 case had no swims). Phase 2 restores 0.01 once per-sport session minimums exist, re-checking the reported case.

Examples, 2 steps (block days end the day before race day):

| Race day | Race's own week (block days) | Race step (Monday: block days) | Step-down | Taper length |
|---|---|---|---|---|
| Sun 28 Mar 2027 | Mon–Sat (6 ≥ 4) | 22 Mar: 6, share 6/7 | 15 Mar: 7 | 13 days |
| Mon 22 Mar 2027 | none (0) | 15 Mar: 7, the last full week | 8 Mar: 7 | 14 days |
| Wed 24 Mar 2027 | Mon–Tue (2 < 4) | 15 Mar: 7, plus 22 Mar: 2 (share 2/7) | 8 Mar: 7 | 16 days |
| Thu 25 Mar 2027 | Mon–Wed (3 < 4) | 15 Mar: 7, plus 22 Mar: 3 (share 3/7) | 8 Mar: 7 | 17 days |
| Fri 26 Mar 2027 | Mon–Thu (4 ≥ 4) | 22 Mar: 4, share 4/7 | 15 Mar: 7 | 11 days |

With 1 step the race step is the same and there is no step-down week. So the taper's length depends on the race's weekday: Sunday to Saturday, 13, 14, 15, 16, 17, 11 and 12 days with 2 steps, and 6, 7, 8, 9, 10, 4 and 5 days with 1 (the race step's own days in either case); the owner confirmed this definition on 2026-12-05 (decision TL-12).

### 7.3 Pruning modes

- **Exact mode (ε = 0):** within the same discrete part, discard a label if another label `dominates` it **and** has cost ≤ its cost. Keep the non-dominated set. Correct by P3; no polynomial worst-case bound.
- **ε-mode:** labels keep their **exact** continuous values (no rounding — rounding would erase small daily changes). Group by `(discrete part, box_key(state, ε))`; keep one label per group, by one of two **keep rules** (`keep`): `cheapest`, the lowest cost (ties → the earlier label), or `fittest`, the lowest **pruning score** (ties → the lower cost, then the earlier label). Bounded states per layer either way.
  - The pruning score is the predicted finish if the race were the next morning: `race_performance(overnight(state))`, except that each sport's z → time conversion reads a table of 4,001 points over ±`Z_MAX` with linear interpolation, so the array search can score a whole layer at once (`prune_score`, `prune_score_batch`; the two agree bit for bit, so both searches keep the same labels). It orders labels inside a box only; the final selection (§7.5) uses `race_performance`.
  - **Plans run two searches** (`solve_eps_two_runs`, decisions FB-1 to FB-5): the `cheapest` search first; if its plan reaches the goal, that is the plan. Otherwise the `fittest` search runs too, and §7.5 picks between the two plans. With a deadline (the API's), the second search stops at it and the first plan is returned. The cheapest rule alone under-trains (decision M3-16): a partial plan that trained and one that rested can share a box, and the rested one is cheaper.

### 7.4 ε sizing [DECISION]

| Dimension | ε |
|---|---|
| bike, run fitness | ≈ 2 min of predicted split, converted to z via `minutes_per_z` at the athlete's start before race-day carry-over (`z_floor` + `fitness_0`; decision RS-6) |
| swim fitness | ≈ 1 min of split |
| fatigue overall, legs | 15 boxes across configured range |
| fatigue upper | 5 boxes |
| weekly minutes | not boxed (exact counter) |

Fitness box ranges: fixed per sport, from 5 % slower than the split at the athlete's start before race-day carry-over (or that start itself when it lies below the curve's slowest 1 %) to 12 % faster than the potential split (percentages in config), independent of D (P4). Details: decision RS-6 in `docs/decisions.md`.

The bike's box width is set from the bike curve alone, but bike fitness also moves the run through the race-day carry-over (§6.3), so for an under-trained cyclist one bike box spans about twice as much predicted finish as bike split: for the reported athlete of decision RS-3, one box above the day-0 state is 120 s of bike split and 231 s of finish at ε scale 1, and 472 s and 911 s at scale 4 (decision RS-6).

Predicted time precision ≈ a few minutes (~1 % of a 7 h goal). Document this in the UI ("predictions are approximate to a few minutes").

### 7.5 Final selection

After layer D−1, apply `overnight`, compute `race_performance` for every label, then apply §2:

- if some label's time ≤ goal: among those, the least cost; ties → the faster, then the first label;
- otherwise, with T* the fastest time over all labels: among the labels with time ≤ T* · (1 + `pick_tolerance`), the least cost; ties → the faster, then the first label. At `pick_tolerance` 0 (production, TL-10; and always without week rules) that is the best-time plan, ties → lower cost, exactly as before the rules; a tolerance > 0 (phase 2 restores 1 %) picks the least cost within it.

Reconstruct the schedule via backpointers. All three searches apply this rule (the DP and the array search share the code; brute force applies it over every schedule). In ε-mode plans, when both searches of §7.3 run, the same rule picks between their two plans (ties → the cheapest search's plan).

Note: exact-mode dominance preserves the min-cost qualifying plan, the best-time plan and the min-cost plan within the tolerance: a pruned label's dominator has no greater cost and, by P3 and the monotone `overnight`, no slower time, so it lies within the same threshold. The selection is exact.

### 7.6 Optional optimisation (phase 2) [PROPOSED]

Reachability bound: `model.optimistic_time(state, days_left)` (best workout every remaining day, no race-day penalty). Run once pruning labels whose optimistic time > goal; if nothing qualifies, rerun without the bound to get the fallback. Exactness preserved.

### 7.7 Memory

Store backpointers per layer compactly (workout id as uint8, parent index as uint32). Keep only current and next layer's states in full. If memory becomes a problem, add checkpoint-and-recompute.

### 7.8 Brute force (reference)

`search/brute_force.py`: enumerate all K^D schedules for tiny instances, keep those that pass every rule of §7.2 (the session cap and the week cap are checked during enumeration, the week cap against the state before each step and the week's running total; the ceiling, the minimum and the one-session rule on the finished schedule), and apply §7.5. Used only by tests and the speedup benchmark.

---

## 8. Complexity claims (to defend in interview)

- **Brute force:** O(K^D) schedules.
- **DP:** O(D · K · S · c_step), S = max labels per layer.
  - ε-mode: S ≤ (number of ε-boxes) × (weekly-counter values). Box count is fixed by ε and fixed ranges (P4), so time is **linear in D**, and exponential in the number of state dimensions (a deliberate budget: V1 = up to 6 continuous dims).
  - Exact mode: correct, no polynomial worst-case bound; used for verification and medium-size comparison.
- **Exactness statement:** "Exact mode returns the optimal schedule for the model. ε-mode returns the optimal schedule up to ε-merging; the measured gap to exact mode is reported."
- **Proof obligation (open):** bound on accumulated ε error over D days. Expected to stay bounded if the fitness/fatigue dynamics are contracting (decay + diminishing returns). Until proven, report the measured gap only.

Do **not** claim unmeasured speedups. Report measured speedup on instances where brute force runs; describe growth rates otherwise.

---

## 9. Testing & benchmarks

**Property tests (hypothesis):**
- DP exact mode == brute force on random ToyModel instances (D ≤ 7, K ≤ 6, random ceilings/goals), including the no-qualifier fallback.
- ε → 0 reproduces exact mode.
- P1–P4 hold for ToyModel and PhysioModelV1 on random states/workouts.
- Weekly ceiling and min-one-session rules are never violated in returned plans.

**Unit tests:** quantile conversions (monotone, invertible within tolerance, faster ⇒ higher z), anchor conversions, catalogue validation (durations multiple of 15, non-negative loads).

**Benchmarks (`benchmarks/`, results written to `report.md`):**
1. Runtime + peak memory vs block length: 8, 12, 16, 20, 24 weeks; linear fit and R².
2. Runtime vs catalogue size K.
3. DP vs brute force on small instances (e.g. D = 7, K = 9 ≈ 4.8 M schedules): measured speedup.
4. ε-mode vs exact mode cost/time gap on medium instances.
5. Plan diagnostics on a reference 70.3 athlete: weekly hours curve, presence of a taper, sport balance. (A taper emerging without being coded is a model sanity check, not a guarantee.)

Working latency target [PROPOSED]: 16-week 70.3 block in under ~1 minute on a laptop.

---

## 10. API & UI

### 10.1 API (FastAPI) [PROPOSED shape]

| Method | Path | Purpose |
|---|---|---|
| GET | `/events` | List events (for goal picker) |
| POST | `/plans` | Body: Profile. Returns `202 {job_id}` |
| GET | `/plans/{job_id}` | `{status: queued|running|done|failed, progress, result?}` |
| GET | `/plans/{job_id}/export.csv` | Plan as CSV |
| GET | `/plans/{job_id}/export.ics` | Plan as calendar file (nice-to-have) |

Jobs run in a background process pool; job state in SQLite. Progress = layers completed / D.

**Plan result:**

```
PlanResult
  qualified: bool
  predicted_finish_seconds, goal_seconds, miss_seconds (if not qualified)
  predicted_splits: {swim, t1, bike, t2, run}
  total_fatigue_cost
  days: [ { date, workout_id | rest, name, sport, duration_min,
            segments_absolute: [ {duration|distance, target: "260 W" | "4:10/km" | "1:45/100m", repeats} ] } ]
  weekly_summary: [ { week_start, minutes_used, ceiling_minutes } ]
  model_provenance: [ {parameter, value, status, source} ]
  search_meta: { mode, eps, layers, max_labels, runtime_s }
```

### 10.2 UI (React) [DECISION: FastAPI + React; screens PROPOSED]

1. **Onboarding wizard:** goal event + goal time → block dates → weekly hours ceiling → gender/age group → benchmarks (with "I don't have this" → extrapolate) → recent weekly hours.
2. **Generating:** progress bar from `/plans/{id}`.
3. **Plan view:** week-by-week calendar; each day shows workout name, duration, absolute targets; weekly "X of Y hours used"; header with predicted finish vs goal (or "closest plan misses by N min").
4. **Workout detail:** segment list with absolute targets.

No fatigue inputs, no per-workout rationale. [DECISION]

---

## 11. Decision log

| # | Decision | Label |
|---|---|---|
| 1 | One full-block schedule; no re-planning in V1 | DECISION |
| 2 | Qualify → min fatigue cost; else closest predicted time; no tolerance on the goal (`pick_tolerance` 0 in production, TL-10; at a tolerance > 0, the least cost within it of the closest time, §7.5; phase 2 restores 1 %) | DECISION |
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

---

## 12. Open items (not blocking the build)

- **Which results sites to scrape** (method decided: scraping, §5.1), and whether each one's terms allow it; reference population; course-factor approach if pooling races.
- **`recent_weekly_hours` onboarding input** — proposed in §5.2, owner to confirm.
- All PhysioModelV1 parameter values (τ, diminishing-returns form, transfer magnitudes, tolerance and fatigue thresholds, race-day penalty, cost function).
- Benchmark → event-split conversion functions.
- Proof of bounded ε error accumulation.
- Whether a ramp/consecutive-rest constraint is needed (decide from benchmark diagnostics).
- V2 candidates: two-time-scale fitness, maintenance effects, blocked days, wearables, re-planning.

---

## 13. Build order

1. **M1 — Search core:** model interface, ToyModel, DP (exact + ε), brute force, property tests, CLI. *Done when exact mode == brute force across property tests.*
2. **M2 — Data:** events DB schema, quantile functions, synthetic fixture, catalogue schema + v1 catalogue, profile + anchors.
3. **M3 — PhysioModelV1:** config loader with status labels, model implementation, P1–P4 property tests, `model_provenance` output.
4. **M4 — Benchmarks:** scaling, speedup, ε gap, diagnostics → `benchmarks/report.md`.
5. **M5 — API:** FastAPI endpoints, background jobs, exports.
6. **M6 — UI:** onboarding, progress, plan view, workout detail.
7. **M7 — Real data:** scraper adapter(s) for the chosen source(s) after the terms check; run ingestion; replace fixture.
