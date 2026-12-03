# Realistic starting estimate — design

Date: 2026-12-03. Status: approved by the owner on 2026-12-03; amended during the build.

## Why

The owner entered their own measurements into the web app and got a plan of one 30-minute easy run a week, with a predicted half-Ironman finish of 5:15. They had never cycled and were running 0 hours a week.

The optimiser did what it is built to do. The model believed the athlete could finish in 5:17:55 after 15 weeks of complete rest, which already beat the 6:00 goal, so the cheapest plan the rules allow was chosen. The fault is in the starting estimate. Reproduced from the stored request (`synthetic-703`, male 18–24, 5 km in 24:00, CSS 400 m 5:00 and 200 m 2:00, no bike benchmark, recent weekly hours swim 1, bike 0, run 0):

| Leg | Estimate today | How it was reached |
|---|---|---|
| Swim | 0:30:00 | CSS × 0.95 |
| Bike | 2:35:07 | No benchmark: placed 0.5 z below the strongest sport (swim, z +1.43), so z +0.93. Implied FTP 274 W. |
| Run | 2:02:25 | 5 km speed × 0.94 × 0.88, whatever the athlete's training |
| Finish | 5:16:42 | Legs plus median transitions |

Three causes:

1. **A missing benchmark is read as "nearly as good as the best sport".** Recent hours in that sport are ignored.
2. **A short test is converted to a long-race pace by fixed factors.** Nothing depends on endurance, on the legs that come before, or on how much the athlete trains.
3. **The estimate never has to be earned.** The model splits ability into a permanent floor and a trainable part sized by recent weekly hours. With 0 recent hours the whole estimate is floor: training can only add to it, and resting loses nothing.

## Goals

- An athlete who has not trained for a sport starts with a starting estimate well below what their short test alone suggests, and has to train to close the gap.
- A sport with no benchmark and no recent training starts as a beginner's, not near the athlete's best sport.
- A weak earlier leg slows a later leg (the run off the bike).
- An athlete already training at a normal volume for the event keeps today's starting estimate. Their plan may still change a little (see "Calls made in this design").

## Non-goals

- Fitting any parameter to data. There is no training data; every new number is a placeholder with `status: assumption`.
- A separate endurance quantity per sport (approach B below).
- Search speed, the ε-mode selection rule, and the user interface.
- Replacing the synthetic field with real race results.

## Anti-goals

- A plan that meets a goal by resting, for an athlete who is not already trained for the event. This is about the starting estimate being honest: when a goal really is slower than the starting estimate, a near-rest plan is still the right answer under spec §2.
- A physiological constant written in code instead of `physio_v1.yaml`.
- A slower estimate for an athlete who trains more, all else equal, with or without a benchmark.
- A change to the estimate of an athlete at or above the reference volume.

## Constraints

- **No new state.** The model's state stays fitness per sport plus the fatigue components. The search's work multiplies with each added quantity, and a 16-week plan already takes over three minutes.
- **The model contract holds** (spec §6.1, P1–P4, monotone overnight, dominance): more fitness is never slower, more fatigue never faster.
- **The batch search still equals the reference search** (decision M4-2). `search/dp.py`, `labels.py`, `brute_force.py`, `problem.py`, `model/interface.py` and `model/toy.py` do not change.
- **Every new number lives in `engine/optimiser/config/physio_v1.yaml`** with `value`, `status: assumption` and `source`, and appears in `model_provenance`.
- **Same input, same output.**
- **The API response keeps its shape.** `baseline_finish_seconds` keeps its name and now carries the new starting estimate.

## Approaches considered

- **A. The starting estimate depends on recent training, and the difference is earnable.** A short test measures potential; with little recent volume the race estimate starts below it, and training closes the gap through the fitness the model already tracks. No new state. Weakness: endurance and speed are one number per sport.
- **B. Endurance as its own tracked quantity per sport**, built by long sessions and lost slowly. The most faithful, but it adds up to three quantities to the state and would multiply planning time.
- **C. Race-day carry-over in the prediction.** A later leg is penalised when the athlete is under-trained for an earlier one. Computed only when predicting the race, so it costs the search nothing. On its own it does not stop "rest and still qualify".

**Chosen by the owner: A and C together, plus a beginner rule for a missing benchmark.** Between them they address all three causes without slowing the search. B is left until planning is faster.

## Design

### 1. Reference training volume

New parameter `reference_weekly_hours`: for each event type, the weekly hours per sport at which the existing short-test conversion factors (`bike_race_fraction_of_ftp`, `run_race_fraction_of_threshold_speed`, `swim_race_fraction_of_css`) are taken to hold.

Placeholders:

| Event type | Swim | Bike | Run |
|---|---|---|---|
| `ironman_70_3` | 2 | 5 | 3 |
| `marathon` | – | – | 5 |
| `half_marathon` | – | – | 4 |
| `10k` | – | – | 3 |

An event type with no entry is a configuration error naming the parameter and the event type.

Two fitness vectors follow, both computed with the model's existing steady-state calculation (the same one that sets initial fitness today, transfer between sports included):

- `F_ref`: steady-state fitness at the reference hours for the event.
- `F_now`: steady-state fitness at the athlete's recent weekly hours (this is today's initial fitness, unchanged).

### 2. Starting estimate (approach A)

The benchmark still gives a z per sport exactly as today. Call it the **potential** z, `z_pot`.

- Today: floor = `z_pot − F_now`.
- New: floor = `z_pot − max(F_now, F_ref)`, per sport.

The model's z for a sport remains floor + fitness − fatigue drag, so on day 0 an athlete below the reference volume starts `F_ref − F_now` below their potential and earns it back as fitness rises. An athlete at or above the reference volume is unchanged.

Initial fitness and initial fatigue are computed as today.

### 3. A sport with no benchmark

A sport with no benchmark gets a potential, and rule 2 then applies to it like any other sport:

```
S          = strongest measured sport's z_pot − missing_benchmark_z_penalty      (today's rule)
B          = beginner_z + F_ref for that sport                                   (a beginner, once trained to the reference)
shortfall  = max(0, 1 − h_now / h_ref) for that sport, 0 when h_ref is 0          (1 with no hours, 0 at or above the reference)
z_pot      = S − shortfall × max(0, S − B)
```

`h_now` is the athlete's recent weekly hours in that sport and `h_ref` the event's `reference_weekly_hours` for it. The shortfall is linear in the sport's own hours: training in other sports gives it no credit here (it still raises the sport's fitness through transfer, which shrinks the deficit of rule 2). The deficit and the race-day carry-over keep using fitness.

- `beginner_z` is a new parameter (placeholder −1.5, about the slowest 7 % of the field): where someone who has never trained the sport starts.
- With 0 recent hours in the sport and a strong best sport, `z_pot` is `B` and day 0 is `beginner_z` plus whatever fitness other sports transfer to it (none for the reported case, who does not run): the reported case's bike starts at z −1.5 (before carry-over) and can reach z −0.84 at reference fitness.
- At or above the reference hours for the sport the shortfall is 0, so `z_pot` is `S`: an athlete who trains the sport normally but has not tested it keeps today's estimate.
- With a weak best sport (`S` below `B`), `z_pot` is `S` at any volume, so a missing sport never starts better than the athlete's measured sports suggest.
- The potential rises in proportion to the sport's own recent hours, from `B` at 0 hours to `S` at the reference hours. There is no jump between "0 hours" and "some hours", and more hours in any sport are never slower.
- The sport is still flagged `extrapolated`, and still gets an anchor by inverting the split model (decision M2-12) at its day-0 z before carry-over, so its workouts carry beginner-level absolute targets.
- No benchmark for any sport of the event stays an error.

An earlier draft of this section capped the potential at `B` whatever the athlete's training. That contradicted the goal that an athlete training at a normal volume keeps today's estimate; it was corrected during the build. A first correction weighted the move by fitness (`F_now / F_ref`), which the final review showed gave the credit back too quickly: fitness rises steeply at low volume, so 1 hour a week of cycling (20 % of the reference) earned 37 % of the move, and 2 hours a week put the reported athlete back inside the 6:00 goal (5:53:32). The weight is now the sport's own hours.

Rule 3 changes spec §5.2 ("extrapolate from the athlete's strongest sport"). The spec text and `docs/decisions.md` are amended in the same change.

### 4. Race-day carry-over (approach C)

When predicting the race, each leg gets an extra penalty in z from every earlier leg of the event:

```
shortfall_t   = max(0, 1 − fitness_t / F_ref_t)          for an earlier leg t
penalty_s     = Σ over earlier legs t of  race_carryover_z[t][s] × shortfall_t
z_s (race)    = floor_s + fitness_s − fatigue drag_s − penalty_s
```

- `fitness_t` is the state's fitness for sport t at race time.
- New parameter `race_carryover_z`, per event type. Placeholders for `ironman_70_3`: swim→bike 0.1, swim→run 0.0, bike→run 0.6. Single-sport events have no earlier leg and no entry.
- An athlete at or above reference fitness in the earlier sport has a shortfall of 0, so the existing 0.88 "off the bike" factor remains the normal brick effect for a trained athlete.
- A carry-over from a sport whose `F_ref` is 0 is a configuration error.
- The penalty falls as fitness rises, so the contract's monotonicity holds.

### 5. What is reported

- `baseline_finish_seconds` (plan result, API, `profile check`) becomes the new starting estimate: each sport at its day-0 z including the carry-over penalty at day-0 fitness, without the fatigue term, plus median transitions. This keeps today's relationship: the model's own day-0 prediction is slower than the reported baseline only by the steady-state fatigue penalty (decision M3-7).
- `profile check` also reports each sport's potential split beside its starting split, so the two can be told apart.
- `model_provenance` lists the three new parameters.

### 6. The ε boxes

The fitness box range per sport is set around the baseline split by `fitness_box_range_pct` (today 5 % slower, 12 % faster). With a lower start, a sport can now improve by more than 12 %: the reported case's run goes from 2:29:36 to 2:02:25, 18 % faster. The range must cover the z an athlete can reach, or distinct states are merged at the edge.

- The box key covers floor + fitness only, so that is what the range must span.
- The range must not depend on the block's length (spec §7.4, P4). Bound it by something the profile fixes, such as steady-state fitness at the weekly hours ceiling.
- A check on the reported case found this needs about as many boxes as today, so it should cost little run time.
- The builder chooses the exact construction and adds a test that the reported case's plan does not sit in an edge box.

### 7. Expected numbers for the reported case

With the placeholders above, computed with the current model's steady-state function:

| Leg | Today | New start | At reference fitness |
|---|---|---|---|
| Swim | 0:30:00 | 0:30:46 | 0:30:00 |
| Bike | 2:35:07 | 3:28:14 | 3:11:42 |
| Run | 2:02:25 | 2:29:36 | 2:02:25 |
| Finish | 5:16:42 | 6:37:47 | 5:53:17 |

These were the design's predictions. The new start was then measured on the built code: the same splits and a finish of 6:37:47 (23866.76 s); the draft had 6:37:46.

## Acceptance

**Model level — automated tests in the ordinary suite. These are the bar.**

1. **The reported case** (profile above, 6:00 goal, 12-hour ceiling, block 2026-12-03 to 2027-03-19; the test writes the profile out itself): bike start no faster than 3:15; run start no faster than 2:20; 15 weeks of complete rest does not meet the goal.
2. **Trained athlete unchanged:** with all three benchmarks and recent hours at or above the reference, the starting estimate equals today's to the second.
3. **More training is never slower:** for fixed benchmarks, including a missing one, raising any recent weekly hours never slows the starting estimate.
4. **No jump:** the starting estimate just below and just above the reference hours differs by less than a second, and so does the estimate for a missing-benchmark sport at 0 hours and at a millionth of an hour a week. The rule is continuous but steep near 0 hours (see Known limits); a bound on the first 0.05 hours a week is pinned as a guard against a jump.
5. **Single sport:** a marathon runner with 0 recent hours starts slower than the conversion factors alone give.
6. **Carry-over:** two athletes identical except for recent bike hours (0 against the reference): the one with 0 has a slower run leg, and the gap between them is larger than with every `race_carryover_z` value set to 0.
7. **Contract and search:** the existing contract property tests and batch-against-reference tests pass unchanged.

**Plan level — run end to end and reported to the owner.**

8. The reported case planned at the API's default ε scale (4): the plan should average at least three sessions a week over its full weeks and include bike sessions. Whether 6:00 is reached is reported, not required.
   - If this takes more than about 30 s it is kept out of the ordinary test run and run before the work is called finished.
   - If it fails while a finer ε scale passes, that is the known ε-mode under-training (decision M3-16). It is reported as such; the placeholders are not tuned to hide it.

## Consequences to carry out in the same change

- `cli/examples/profile_703.json` has recent hours of 1.5 / 4 / 2.5, below the 70.3 reference of 2 / 5 / 3, so its numbers move slightly. Tests pinned to its old numbers are updated with the reason stated.
- `benchmarks/report.md` is regenerated at the end (about an hour), since sections 4 and 5 use that athlete.
- `docs/spec.md` §5.2 and §6.3, and `docs/decisions.md`, are amended: the missing-benchmark rule, the reference volume, the carry-over, and the three new parameters.
- The web app's mock fixtures are left alone; they are fixed sample plans.

## Left to the builder

- Where the shared calculation lives. `compute_baseline` (in `profile/`) knows nothing of fitness today, and the floor is set in the model. One definition must serve both the reported baseline and the model's floor.
- Names of functions and fields, and the layout of tests.
- The final placeholder values, within the acceptance bounds. The values in this document are the starting point.
- How the box range is made to cover the reachable z (section 6).

## Calls made in this design

These were decided by the author, not by the owner, and are open to change:

- **Plans for already-trained athletes may change, though their starting estimate does not.** The carry-over applies whenever race-day fitness in an earlier leg is below the reference (after a taper, for instance), and the box range changes for everyone. Plan regression tests and the benchmark report will move.
- **The missing-benchmark rule is one smooth formula** (section 3), not a switch at 0 hours.
- **The plan-level check is reported, not a hard gate** (acceptance 8).
- **The owner's own measurements appear in this document and in a test.** They can be replaced with made-up numbers that show the same fault before anything is pushed.
- All placeholder values.

## Known limits

- Endurance and speed remain one number per sport: a long ride and a short hard ride differ only in how much stimulus they give.
- **The slow end of the field's curve is capped.** Race times stop at the slowest 1 % of the field (z −2.33). A weak, untrained athlete can start at that cap: on the run, a potential of z −1.0 with 0 hours already starts at 3:04 against a cap of 3:07:31, and anyone weaker is shown exactly 3:07:31. For them the starting estimate stops falling and the first part of their training shows no predicted gain. This comes from the 1–99 % clamp, which is already an open owner decision.
- **The first hours of training in a sport move the estimate a lot.** Steady-state fitness rises steeply at low volume under the placeholder gain curve, so the deficit (rule 2) and the carry-over close quickly; the missing-benchmark rule itself is linear in hours. For the reported athlete, cycling 0.05 hours a week instead of 0 moves the finish by about 83 s, and 0.25 hours by about six and a half minutes (387 s). An earlier draft of acceptance 4 asked for under a second at "a few minutes a week", which this model cannot give; it now asks for continuity.
- **A sport with no benchmark is still estimated from the athlete's strongest sport once they train it, so entering a real benchmark is the remedy.** Measured with the built code for the reported athlete (no bike benchmark, swim 1 h, run 0 h):

  | Bike hours a week | 0 | 0.5 | 1 | 1.5 | 2 | 3 | 5 |
  |---|---|---|---|---|---|---|---|
  | Starting finish | 6:37:47 | 6:25:44 | 6:16:08 | 6:07:51 | 6:00:27 | 5:47:22 | 5:25:35 |
  | Bike split | 3:28:14 | 3:20:29 | 3:14:00 | 3:08:11 | 3:02:51 | 2:53:08 | 2:36:17 |
  | Implied FTP | 132 W | 145 W | 157 W | 169 W | 182 W | 209 W | 272 W |

  An elite athlete with no swim test (FTP 380 W, 5 km in 15:00, bike 5 h and run 3 h a week, male 30–34) starts the swim at 0:49:41 with 0 hours of swimming, 0:42:29 with 0.5 and 0:36:34 with 1.
- **Single-sport athletes get no credit for training outside their event.** Hours in a sport the event does not contain are ignored, so a marathoner (10 km in 45:00, 0 hours of running) cycling 10 hours a week starts at 4:05:13, exactly where one cycling 0 hours does.
- **With these placeholders the bike is the main lever on the run.** Through the bike → run carry-over (0.6) and the transfer from cycling into running fitness, for an athlete with every benchmark (those of `cli/examples/profile_703.json`) against the reference hours of 2 / 5 / 3: not cycling while running 3 hours costs the run about 11.5 minutes; not running while cycling 5 hours costs it about 6.3. This is why the reported plan is bike-heavy (at ε scale 4, 1,815 of its 2,910 training minutes are rides, 360 are bricks and 735 are runs).
- **An untested, untrained last leg lands close to the curve's slow cap.** It stacks the beginner level and the full carry-over: with the benchmarks of `cli/examples/profile_703.json` but no run test and 0 hours in every sport, the run starts at z −2.10 (2:57:53) against the cap of z −2.33 (3:03:50) for male 30–34.
- **Finer ε scales cost more for under-trained athletes**, because their box range is wider (section 6). One `make_plan` run of the reported profile (106 days) on the development laptop, peak memory of the whole process: 1.8 s and 83 MB at scale 4, 16.0 s and 266 MB at scale 2, and 546 s (about nine minutes) and 3.9 GB at scale 1, close to the API's 600 s job limit (`STRIDEOPT_JOB_TIMEOUT_S`).
- **A start below the slowest 1 % still plans.** The ε box range is extended down to the athlete's own start so that training under the cap is not merged away, although the predicted time does not move until the athlete is above the cap.
- Every number here is a placeholder. The plan for the reported case will be more believable, not validated.
