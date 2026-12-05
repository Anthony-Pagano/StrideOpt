# Training-Load Rules (Phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Plans keep training consistent, ramp within an acute:chronic limit, taper in two steps without late long sessions, and, when the goal is out of reach, pick the least risky plan within 1 % of the fastest, with all three searches still agreeing.

**Architecture:** The ratio limit and its soft cost are state-only and live in `PhysioModelV1.step`/`step_batch`. Calendar rules (consistency minimum, taper caps and minimum, late long-session caps) live in a new `WeekRules` carried by `SearchProblem` and are applied identically by the reference search, the array search and brute force. The final pick changes in the shared selection rule. `build_problem` fills the rules from config and the profile.

**Tech Stack:** Python 3.12, NumPy, pytest + hypothesis; no web or API change beyond what the new result values show.

**Spec:** `docs/superpowers/specs/2026-12-04-training-load-rules-design.md` (approved), which amends `docs/spec.md` §7 (search) and §6.3 (model).

## Global Constraints

- Monotonicity (design "the principle that keeps the search exact"): every upper limit is non-decreasing in fitness and non-increasing in fatigue; every lower limit depends only on the profile and the calendar, never on the state. Any new cost term is non-increasing in fitness and non-decreasing in fatigue. Exact mode keeps comparing only partial plans with equal minutes this week.
- `SearchProblem.rules = None` reproduces today's behaviour exactly in all three searches (every existing test passes unchanged).
- The array search still reproduces the reference search exactly (decision M4-2), rules on or off.
- Every number in config with `value`, `status` and `source` (spec §0); the owner's sources cited; coaching conventions labelled as such.
- Same input, same output.
- No attribution trailer on any commit; the owner is the sole author. Never `git stash`. Branch `training-load-rules`; no push.

## Review Focus

1. A beginner (0 recent hours): no lower limit above zero, no division by zero in the ratio (floor), a plan exists.
2. A high-volume athlete at or above the ceiling: minimums capped at the ceiling; week 1 satisfies both the 67 % minimum and the 1.5 ratio.
3. Race dates that split a taper across calendar weeks, and a race on any weekday: taper weeks are well defined and the race-week pro-rating is right.
4. A rule set that leaves no feasible plan: `NoFeasibleSchedule` names the rule that emptied the layer, and ε retries still work.
5. Exact search versus brute force on random small instances with the rules on, including tight ceilings.

---

### Task 1: The ratio limit in the model, and chronic load

**Files:** `engine/optimiser/model/physio_v1.py` (scalar and batch), `engine/optimiser/model/readiness.py` or a new `engine/optimiser/model/load.py` for the chronic conversions, `engine/optimiser/config/physio_v1.yaml`, `engine/optimiser/model/parameters.py` (validation), `docs/spec.md` §6.3 and `docs/decisions.md`, tests under `tests/unit/` and `tests/property/`.

**Interfaces produced:**
- `PhysioModelV1.chronic_weekly_minutes(state) -> float` (total over sports) and `chronic_weekly_minutes_batch(states: np.ndarray) -> np.ndarray`: the weekly minutes that would sustain the state's fitness — invert the steady state per sport to effective daily stimulus, solve the transfer matrix for each sport's own stimulus, convert with per-sport stimulus-per-hour rates (new config `chronic_stimulus_per_hour`, initial values run 52, bike 49, swim 72, `status: assumption`, source: catalogue median). Must be non-decreasing in every fitness component (test it, including through the transfer inversion; clamp negative own stimulus at 0 if the inversion produces it, and say so).
- In `step` (and `step_batch`, identically): for each fatigue component c, `ratio_c = next_fatigue_c / max(steady_fatigue_c(chronic load of the state before the step), floor_c)`; infeasible if any `ratio_c > acwr_max` (1.5); cost gains `acwr_cost_weight * Σ_c max(0, ratio_c − acwr_soft)²` (soft 1.3). New config: `acwr_max`, `acwr_soft`, `acwr_cost_weight`, `acwr_floor` per component. Rest is always feasible (as today).
- The denominator must be non-decreasing in fitness so the limit is monotone. The steady-state fatigue includes the relief factor `1/(1 + relief·f)`, which falls with fitness: check whether the product rises with fitness for every fitness in the box range; if it does not, define the denominator without relief (or another monotone form), say which and why in the report and the decision log. Property test: P3 still holds with the new feasibility and cost.

**Tests:** contract property tests (P1–P4) with the ratio on; the batch path equals the scalar path bit for bit on feasibility and within the existing tolerance on values; the floor makes a 0-hour athlete's first sessions feasible; chronic minutes for the steady state of `recent_weekly_hours` equals those hours ×60 within a stated tolerance when the rates equal the recent-training rate (a self-consistency check).

### Task 2: Week rules in all three searches, and the final pick

**Files:** `docs/spec.md` §7 (amend first), `engine/optimiser/search/problem.py` (`WeekRules`), `engine/optimiser/search/dp.py`, `engine/optimiser/search/labels.py`, `engine/optimiser/search/batch.py`, `engine/optimiser/search/brute_force.py`, `engine/optimiser/model/toy.py` (a `chronic_weekly_minutes` for the toy model, so the rules can be property-tested against brute force on toy instances), tests.

**`WeekRules` (frozen dataclass, all per-day data precomputed by the caller):**
- `min_week_units`: per calendar week (indexed by its Monday), the profile-based minimum in 15-min units, checked when the week closes (Sunday, or the block's last day for the final partial week); only full weeks outside the taper get the consistency minimum; taper weeks get the taper minimum, pro rata.
- `week_cap_fraction`: per day, None or the fraction f of the state's chronic weekly minutes the current week's total may not exceed (taper weeks; race week pro rata); checked when a workout is added, against the state before the step.
- `session_cap_minutes`: per day, None or a per-sport cap on a session's duration (late long sessions; a brick uses its own entry).
- `pick_tolerance`: relative tolerance (0.01) for the final pick when no plan reaches the goal: among surviving plans with predicted time ≤ fastest × (1 + tolerance), the least cost; ties as today.
- Calendar weeks of the taper: the calendar weeks that intersect the final `taper_days` days before race day; the last is race week (cap 0.50, minimum 0.40 of recent hours, both pro rata to its days before race day); earlier taper weeks cap 0.80 and minimum 0.40. Write this definition into spec §7 with an example for a Sunday, a Wednesday and a Monday race.

**Requirements:** identical semantics in all three searches, in the order: per-day session cap filters the workout; ceiling; week cap; model step; Sunday/last-day close checks the minimum (and the existing one-session rule). `rules=None` reproduces today exactly. `NoFeasibleSchedule` messages name the rule that emptied a layer. Exact-mode grouping by `week_units` unchanged.

**Tests:** brute force equals exact mode on random small toy instances with random rules (hypothesis), including tight minimums and caps; array search equals reference search on random small physio instances with rules; each rule unit-tested on hand-built instances; the final pick picks the cheaper plan within tolerance and the strictly fastest when tolerance is 0; taper-week definition for the three weekday cases.

### Task 3: Wiring, the five regression cases, documents and benchmarks

**Files:** `engine/optimiser/planning/plan.py` (`build_problem` fills `WeekRules` from config and the profile), config (`consistency_min_fraction` 0.67, `taper_days` per event type, `taper_cap_fraction` {race_week: 0.50, earlier: 0.80}, `taper_min_fraction` 0.40, `late_session_days` 10, `late_session_cap_minutes` per event type and sport, `beginner_floor_weekly_hours`, `pick_tolerance` 0.01 — each with status and source), `tests/integration/test_training_rules.py`, `docs/decisions.md` (new section), `README.md` limits if they change, `scripts/make_demo_plans.py` output regenerated, `benchmarks/report.md` regenerated at the end (controller).

**Regression cases (ε scale 2, production config), measured numbers in comments:** the owner's 3:30 marathon (the exact profile is not in the repository: use a recreational runner — 10 km in 47:00, recent running 4 h a week, 16-week block, 8 h ceiling, goal 3:30:00, male 30-34 — and say so in the test); a beginner (0 h); the 16-week 70.3 (`cli/examples/profile_703.json`); an impossible goal; a high-volume athlete at or above the ceiling. Assertions per the design's acceptance section. Report search time and partial plans per day before and after for the 16-week 70.3 and the 24-week caps (must stay well inside 240 s), and each case's weekly hours curve.
