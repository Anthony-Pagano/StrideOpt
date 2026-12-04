# Training-load rules (phase 1) — design

Date: 2026-12-04. The owner set the rules, their sources and the phasing in conversation; the calls marked *mine* are open to correction.

## Why

Plans pile training into the end of the block: the live 16-week 70.3 plan has six weeks of a single 30–50 min session, then 6.5–10 h weeks; the owner's 3:30 marathon test had three long runs just before race day. Two causes: fitness remembers about 42 days while fatigue forgets in 4–7, so early training barely counts on race day (filling weeks 1–6 of the 70.3 plan with real training changed its prediction by 29 s); and nothing in the rules asks for consistency, a gradual build or a taper.

## Scope of phase 1

Rules that need no new search state, plus one change to the final pick. Phase 2 (per-sport weekly counters: per-sport consistency, at least 2 sessions per sport, run ramp on running, per-sport ratio) is built only if the triathlon test cases still look wrong after phase 1; it starts with a measured prototype of its search cost.

## The principle that keeps the search exact *(mine)*

Exact mode discards a partial plan when another one is at least as fit, no more fatigued, no more expensive and in the same week position (spec §7.3, property P3). That is only sound if being fitter or less fatigued never makes a rule harder to satisfy. So:

- **upper limits** may depend on the state through fitness (a fitter athlete may do more) and fatigue (a more fatigued athlete may do less): monotone, exact-safe;
- **lower limits** (minimum weekly volume) depend only on the profile, never on the state: a fitter partial plan must never face a higher minimum.

ε-mode does not use dominance and is unaffected either way. The brute-force checker verifies the exact search under the new rules on small cases.

## Units *(mine)*

Fitness is in race-performance units built from training stimulus, not minutes. The rules compare like with like:

- **Chronic volume in minutes** for a sport is the weekly time that would sustain the state's fitness in that sport: invert the steady state (fitness → effective daily stimulus → each sport's own stimulus through the inverse transfer matrix) and convert stimulus to minutes with a per-sport rate (config, `status: assumption`, initial values from the catalogue's median stimulus per hour: about 52 run, 49 bike, 72 swim). The questionnaire's recent hours were turned into stimulus at 50 an hour; the per-sport rates replace that single figure for this conversion, and the decision log notes the mismatch for swimming.
- **The acute:chronic ratio** compares load to load: a fatigue component against the steady-state fatigue that the chronic load would produce.

## Rules

All numbers in `physio_v1.yaml` (or a new rules section of config), each with `status` and `source`.

1. **Consistency (lower limit, profile-based).** Outside the taper, every full week's total minutes ≥ 67 % of the athlete's recent weekly total from the questionnaire, capped at the weekly ceiling. Below a beginner floor of recent volume the minimum is 0 (the existing one-session rule still applies). Source: the minimum-dose review (performance kept with volume cut by up to a third for long efforts). *Mine:* profile-based rather than a moving 4-week average, by the principle above; it stops near-empty weeks for anyone who trains now, and later weeks are kept up by the taper and ratio rules.
2. **Acute:chronic ratio (upper limit, state-based).** For each fatigue component (legs, upper body, overall): fatigue ÷ max(steady-state fatigue at the chronic load, floor) ≤ 1.5. A soft cost from 1.3 (weight in config). The grouping of sports into body parts is a modelling choice; the studies measured sports. Run and bike already load the legs with different weights (run 1.3, bike 1.0, placeholders); revisited, not changed, in phase 1.
3. **Taper (by calendar).** Length by event type: 14 days for marathon and 70.3, 10 for half marathon, 7 for 10 km (config). Upper limits on total minutes relative to the chronic volume at the start of the taper (pre-taper volume): the second-to-last week ≤ 80 %, race week ≤ 50 % pro rata to its days before race day. *Mine:* the lower ends of the owner's ranges (70 %, 40 %) and the "≥ 80 % of normal sessions, keep race-pace work" rules need state and move to phase 2; the upper limits prevent race-week overload, which is the observed problem. Sources: the taper meta-analysis (two weeks; volume cut 41–60 %) and the endurance-specific review.
4. **No long sessions late.** In the final 10 days, no session over a per-event, per-sport cap (for example 90 min of running before a marathon). Labelled coaching convention.
5. **Final pick when no plan reaches the goal.** Among the surviving plans within 60 s (config) of the fastest, pick the one with the least cost (fatigue plus the ratio's soft cost); a plan that reaches the goal is still picked as today. Applied identically by all three searches.

## Where each rule lives

- The ratio limit and its soft cost are state-only (no day): in the model's `step`, so the contract (P1–P4) and the batch path cover them.
- Consistency, taper and the late long-session cap depend on the calendar: in the search's transition rules, implemented identically in the reference search (`search/dp.py`), the array search (`search/batch.py`) and the brute-force checker, with the rule parameters carried by `SearchProblem`. Spec §7 is amended first so all three are built to one text.
- The final pick: in the shared selection rule of all three searches.

## Test cases (acceptance)

Four profiles, planned at the API's ε scale 2, become regression tests with the measured numbers in comments:

1. the owner's 3:30 marathon test: no week under the consistency minimum, a two-step taper, no run over the late cap in the final 10 days;
2. a beginner (0 recent hours): plans normally (floor), no crash, no impossible minimum;
3. the 16-week 70.3 (`cli/examples/profile_703.json`): no near-empty early weeks; report whether bike and swim are still crammed (the phase 2 trigger);
4. an impossible goal: the pick within 60 s of fastest has a lower cost than the strictly fastest when they differ, and the share of weeks at the 1.5 limit is reported.

Plus: the exact search still matches brute force on random small instances with the rules on; the batch search still matches the reference search; search time and partial plans per day before and after for the 16-week 70.3 and the 24-week caps (must stay well inside the live site's 240 s); the benchmark report regenerated.

## Non-goals

Per-sport rules (phase 2), two-timescale fitness, changing the fitness or fatigue time constants.
