# Training-load rules (phase 1) — design

Date: 2026-12-04. The owner set the rules, their sources and the phasing in conversation, and approved this design with the two departures below (profile-based minimums; taper lower bounds and frequency rules moved to phase 2) and three additions (a taper-week minimum, a relative tolerance for the final pick, a high-volume regression case). Calls marked *mine* are open to correction.

## Why

Plans pile training into the end of the block: the live 16-week 70.3 plan has six weeks of a single 30–50 min session, then 6.5–10 h weeks; the owner's 3:30 marathon test had three long runs just before race day. Two causes: fitness remembers about 42 days while fatigue forgets in 4–7, so early training barely counts on race day (filling weeks 1–6 of the 70.3 plan with real training changed its prediction by 29 s); and nothing in the rules asks for consistency, a gradual build or a taper.

## Scope of phase 1

Rules that need no new search state, plus one change to the final pick (built, but set to 0 in phase 1: see rule 5). Phase 2 (per-sport weekly counters: per-sport consistency, at least 2 sessions per sport, run ramp on running, per-sport ratio) is built only if the triathlon test cases still look wrong after phase 1; it starts with a measured prototype of its search cost. **Phase 2 also restores the 1 % pick tolerance** (the owner's decision of 2026-12-05, decision TL-10) once per-sport session minimums exist, and re-checks the reported case: `test_the_reported_plan_trains_every_sport` (`tests/integration/test_reported_case.py`) must pass at 1 %.

## The principle that keeps the search exact *(mine)*

Exact mode discards a partial plan when another one is at least as fit, no more fatigued, no more expensive and has used exactly the same minutes this week (spec §7.3, property P3; `search/labels.py` groups candidates by `week_units` before comparing them, and ε-mode groups by minutes this week and box). That is only sound if being fitter or less fatigued never makes a rule harder to satisfy. So:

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
3. **Taper (by calendar).** Length by event type: 14 days for marathon and 70.3, 10 for half marathon, 7 for 10 km (config). Upper limits on total minutes relative to the state's chronic volume (*mine:* the current state's, which changes slowly during a taper, since the value at the taper's first day is not kept): the second-to-last week ≤ 80 %, race week ≤ 50 % pro rata to its days before race day. **Lower limit (owner's addition, profile-based):** every taper week's total minutes ≥ 40 % of the athlete's recent weekly hours from the questionnaire, pro rata to the days before race day and excluding the race, capped at the ceiling and never above the same week's upper limit; below the beginner floor it is 0. *Mine:* the lower ends of the owner's ranges (70 %, 40 %) and the "≥ 80 % of normal sessions, keep race-pace work" rules need state and move to phase 2; the upper limits prevent race-week overload, which is the observed problem. Sources: the taper meta-analysis (two weeks; volume cut 41–60 %) and the endurance-specific review.

   *Amended 2026-12-05, the owner's confirmed decisions (decision log TL-12 and TL-13; spec §7.2.1 supersedes this rule's lengths and its "never above" clause):* **(a) Taper by calendar steps.** Config holds the number of calendar-week steps (`taper_steps`: marathon and 70.3 2, half marathon and 10 km 1), not days. The race step is the last calendar week with at least 4 days before race day, with any later week of 1–3 such days; each further step is the week before. The length therefore depends on the race's weekday: Sunday to Saturday, 13, 14, 15, 16, 17, 11 and 12 days with two steps, and 6, 7, 8, 9, 10, 4 and 5 days with one; the half marathon and 10 km taper identically; a Thursday race has ten days at the 50 % cap, a Friday race four. Why: the week rules count whole calendar weeks, and state-free calendar rules keep the search exact. **(b) The upper limit yields to the minimum.** A taper week's cap is never below its minimum (the reverse of "never above the same week's upper limit" above): the cap depends on the state, a minimum lowered to it would too, and a cap below the minimum empties the search at the week's close. *The owner's decision, confirmed 2026-12-05 (TL-11):* the cap also never falls below one shortest catalogue session, so an athlete with little fitness in the race's sports can still train in a capped week. *Amended 2026-12-05, the owner's decision (TL-15):* **(c) Below the beginner floor, one session per taper week.** Instead of 0, the lower limit below the beginner floor is one shortest catalogue session (the cap floor) in each taper calendar week, never above the ceiling pro rata; a week whose only day is race eve has none, so a forced session never has to go on race eve. Weeks outside the taper keep no minimum below the floor. Why: without it, low-volume athletes on short blocks got plans of rest days only; the minimum is profile- and calendar-only, so the search stays exact. *Amended 2026-12-05, the owner's decision (TL-13):* **(d) Race eve is never forced, for any athlete.** A taper calendar week whose only day before race day is race eve has no lower limit, the 40 % one included (before a Tuesday race, the Monday; a 1-day block). A 1-day week that is not race eve (a block starting on a Sunday inside the taper) keeps its lower limit. It keeps its upper limit and the one-session floor, so the optimiser may still schedule a race-eve session where it predicts a gain: "depends if an easy run would be optimal". Why: the owner's coaching choice; a lower limit that is calendar-only keeps the search exact.
4. **No long sessions late.** In the final 10 days, no session over a per-event, per-sport cap (for example 90 min of running before a marathon). Labelled coaching convention.
5. **Final pick when no plan reaches the goal.** Among the surviving plans whose predicted finish is within 1 % (config) of the fastest plan's predicted finish (owner's change from a fixed 60 s), pick the one with the least cost (fatigue plus the ratio's soft cost); a plan that reaches the goal is still picked as today. Applied identically by all three searches. **Decision of 2026-12-05 (owner, TL-10): `pick_tolerance` is 0 in phase 1**, so the pick is the fastest plan, ties to the lower cost, as before the rules: measured at 1 % (TL-8), the cheaper pick dropped whole sports in the triathlon cases (the reported untrained 70.3 case had no swims; the 16-week 70.3 fell from 113.5 to 101 hours). The mechanism stays, tested at 1 %; phase 2 restores 1 % once per-sport session minimums exist, re-checking the reported case (`test_the_reported_plan_trains_every_sport` must pass at 1 %).

## Where each rule lives

- The ratio limit and its soft cost are state-only (no day): in the model's `step`, so the contract (P1–P4) and the batch path cover them.
- Consistency, taper and the late long-session cap depend on the calendar: in the search's transition rules, implemented identically in the reference search (`search/dp.py`), the array search (`search/batch.py`) and the brute-force checker, with the rule parameters carried by `SearchProblem`. Spec §7 is amended first so all three are built to one text.
- The final pick: in the shared selection rule of all three searches.

## Test cases (acceptance)

Four profiles, planned at the API's ε scale 2, become regression tests with the measured numbers in comments:

1. the owner's 3:30 marathon test: no week under the consistency minimum, a two-step taper, no run over the late cap in the final 10 days;
2. a beginner (0 recent hours): plans normally (floor), no crash, no impossible minimum;
3. the 16-week 70.3 (`cli/examples/profile_703.json`): no near-empty early weeks; report whether bike and swim are still crammed (the phase 2 trigger);
4. an impossible goal: the pick within 1 % of the fastest has a lower cost than the strictly fastest when they differ, and the share of weeks at the 1.5 limit is reported. With the production tolerance of 0 (TL-10) the test checks that production picks the strictly fastest plan, and the 1 % mechanism on the same profile with `pick_tolerance` 0.01. The benchmark report (section 6) gives every case's largest ratio and days at the cap.

5. a high-volume athlete near the ceiling (recent weekly hours at or above the ceiling): in week 1 the 67 % minimum and the 1.5 ratio limit never conflict (the plan exists and week 1 satisfies both), and the minimum is capped at the ceiling.

The minimum and the ratio limit cannot conflict in week 1 by construction: the chronic load starts at the steady state of the athlete's recent hours, so their recent volume sits at a ratio of about 1.0, and 67 % of it (capped at the ceiling) is well inside 1.5; the test checks it.

Plus: the exact search still matches brute force on random small instances with the rules on; the batch search still matches the reference search; search time and partial plans per day before and after for the 16-week 70.3 and the 24-week caps (must stay well inside the live site's 240 s); the benchmark report regenerated.

## Non-goals

Per-sport rules (phase 2), two-timescale fitness, changing the fitness or fatigue time constants.
