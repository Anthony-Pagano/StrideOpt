# StrideOpt benchmark report

- Commit: 980aec2 with uncommitted changes
- Date: 2026-12-06
- Machine: Linux-6.6.87.2-microsoft-standard-WSL2-x86_64-with-glibc2.39; processor Intel(R) Core(TM) Ultra 9 185H; 22 logical CPUs; Python 3.12.3, NumPy 2.5.5
- Timeout per measurement: 900 s
- This was a full-size run.

## How to reproduce

```
uv run python -m benchmarks.report
```

## 1. Run time and memory against block length

Each row is one run in a fresh process. Run time is the search call only: it leaves out building the instance, so it is not the time to produce a plan (section 5 gives that for one plan). Memory is the peak resident memory of the measuring process (interpreter, NumPy and instance building included). The row "the same process without the search" builds the instance of the table's smallest row the same way and stops before searching; its peak memory is what a measuring process uses without a search.

**PhysioModelV1**

| days | workouts (K) | workouts by sport | engine | run time | peak memory | max labels | total labels |
|---|---|---|---|---|---|---|---|
| 56 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 20.7 s | 632 MB | 61,992 | 1,096,498 |
| 84 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 55.3 s | 926 MB | 91,605 | 2,685,517 |
| 112 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 102 s | 1013 MB | 101,449 | 4,501,840 |
| 140 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 155 s | 1062 MB | 105,736 | 6,389,124 |
| 168 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 186 s | 1107 MB | 106,198 | 8,307,805 |
| 56 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | the same process without the search | no search | 66 MB | — | — |

Linear fit over 5 finished runs: run time ≈ -68.5 s + 1.54 s · days, R² = 0.994. It describes these points only and is not extrapolated.

The 112-day row is a 16-week block; its run time is the search alone.

**Toy model**

| days | workouts (K) | engine | run time | peak memory | max labels | total labels |
|---|---|---|---|---|---|---|
| 56 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 2.50 s | 75 MB | 4,221 | 110,206 |
| 84 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 4.72 s | 75 MB | 4,221 | 175,674 |
| 112 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 6.66 s | 75 MB | 4,221 | 241,142 |
| 140 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 9.35 s | 75 MB | 4,221 | 306,610 |
| 168 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 7.92 s | 76 MB | 4,221 | 372,078 |
| 56 | 9 | the same process without the search | no search | 64 MB | — | — |

Linear fit over 5 finished runs: run time ≈ 0.0461 s + 0.0552 s · days, R² = 0.826. It describes these points only and is not extrapolated.

## 2. Run time against catalogue size

PhysioModelV1, block length fixed, the number of workouts offered (K) varied. An instance with K workouts holds rest plus K − 1 workouts taken round-robin across the catalogue's sports, in catalogue order within each sport; the column "workouts by sport" gives what each run actually had.

| workouts (K) | workouts by sport | days | engine | run time | peak memory | max labels | total labels |
|---|---|---|---|---|---|---|---|
| 5 | rest 1, bike 1, run 1, swim 1, brick 1 | 28 | batch ε-mode, ε scale 1 | 0.0362 s | 67 MB | 215 | 1,855 |
| 10 | rest 1, bike 3, run 2, swim 2, brick 2 | 28 | batch ε-mode, ε scale 1 | 0.126 s | 71 MB | 1,830 | 19,641 |
| 20 | rest 1, bike 6, run 5, swim 5, brick 3 | 28 | batch ε-mode, ε scale 1 | 0.838 s | 107 MB | 9,941 | 104,052 |
| 30 | rest 1, bike 9, run 9, swim 8, brick 3 | 28 | batch ε-mode, ε scale 1 | 1.29 s | 137 MB | 11,381 | 124,341 |
| 41 | rest 1, bike 15, run 13, swim 9, brick 3 | 28 | batch ε-mode, ε scale 1 | 1.92 s | 171 MB | 12,844 | 140,177 |

## 3. Speed-up

Each ratio is a single comparison on the stated instance and says nothing about other instances.

**toy_exact_vs_brute_force**

- Engine A: brute force (toy model, 7 days, K = 9). Schedules that passed every rule (schedules_evaluated): 2,861,258; size of the full space K^D = 9^7 = 4,782,969.
- Engine B: exact mode (toy model, 7 days, K = 9).
- On this instance, engine A took 6.82 s and engine B took 0.00791 s (A/B = 862).
- Engine B was faster than engine A on this instance.
- Compared: qualified flag, total cost and predicted time (cost and time to a relative 1e-09); the two engines agreed on them.
- Their schedules differed.

**physio_exact_vs_brute_force**

- Engine A: brute force (physio model, 6 days, K = 5, workouts by sport: rest 1, bike 1, run 1, swim 1, brick 1). Schedules that passed every rule (schedules_evaluated): 1,503; size of the full space K^D = 5^6 = 15,625.
- Engine B: exact mode (physio model, 6 days, K = 5, workouts by sport: rest 1, bike 1, run 1, swim 1, brick 1).
- On this instance, engine A took 0.141 s and engine B took 0.834 s (A/B = 0.170).
- Engine B (exact mode) was slower than engine A on this instance; this is not a speed-up.
- Exact mode's largest layer held 1,612 labels; brute force evaluated 1,503 schedules. On this instance dominance pruning removed too few labels to pay for its own cost.
- Compared: qualified flag, total cost and predicted time (cost and time to a relative 1e-09); the two engines agreed on them.
- Their schedules were identical.

**physio_batch_vs_reference**

- Engine A: reference ε-mode, ε scale 1 (physio model, 14 days, K = 41, workouts by sport: rest 1, bike 15, run 13, swim 9, brick 3).
- Engine B: batch ε-mode, ε scale 1 (physio model, 14 days, K = 41, workouts by sport: rest 1, bike 15, run 13, swim 9, brick 3).
- On this instance, engine A took 2.07 s and engine B took 0.136 s (A/B = 15.2).
- Engine B was faster than engine A on this instance.
- The two engines returned the same answer: identical schedules, and the same qualified flag, total cost and predicted time (cost and time to a relative 1e-09).

## 4. ε-mode against the optimum

Two parts: ε-mode against brute force on small PhysioModelV1 blocks, and ε-mode against exact mode on ToyModel instances (decision M4-9). The ε rows against brute force are the two-run search plans use: today's cheapest-label-per-box search, and, when its plan misses the goal, a second search that keeps the fittest label per box, then the final pick between the two.

### ε-mode against brute force on PhysioModelV1 blocks

**Instance.**

- Block: 8 training days from 2027-04-05, race day 2027-04-13.
- Workouts: rest, bike_endurance_60, run_tempo_45, swim_endurance_45, bike_threshold_60.
- Athletes (they differ only in recent training volume): trained: the profile's own recent training; untrained: recent weekly hours swim 0, bike 0, run 0; heavy: recent weekly hours swim 3, bike 8, run 5.
- Goal kinds: far: t* (brute force's best time) -600 s; just_inside: t* (brute force's best time) +20 s; easy: t* (brute force's best time) +600 s; eps_reachable: ε-mode's own best time at that scale +5 s.
- ε scales: 0.25, 0.5, 1, 2.

**Summary by ε scale.** Tightest goal margin: seconds above the best achievable time that ε-mode still met on every case. Time lost: ε-mode's predicted time minus brute force's, on goals out of reach. Cost ratio: ε-mode's total cost over brute force's, over the cases where both engines qualified and the optimum's cost is above zero; a zero-cost optimum has no ratio and shows "—" in the table.

| ε scale | tightest goal margin | time lost on out-of-reach goals | cost ratio, eps_reachable | cost ratio, just_inside | just_inside goals ε missed | cost ratio, easy | truth violations |
|---|---|---|---|---|---|---|---|
| 0.25 | 4.1 s | 0.0 s to 4.1 s | 1.00 to 1.04 (n = 3) | 1.00 to 1.15 (n = 3) | 0 of 3 | 1.00 to 1.00 (n = 3) | 0 |
| 0.5 | 4.6 s | 0.0 s to 4.6 s | 1.00 to 1.05 (n = 3) | 1.00 to 1.00 (n = 3) | 0 of 3 | 1.00 to 1.00 (n = 3) | 0 |
| 1 | 4.5 s | 0.0 s to 4.5 s | 1.00 to 1.04 (n = 3) | 1.00 to 1.15 (n = 3) | 0 of 3 | 1.00 to 1.00 (n = 3) | 0 |
| 2 | 12.3 s | 0.0 s to 12.3 s | 1.00 to 1.03 (n = 3) | 1.00 to 1.15 (n = 3) | 0 of 3 | 1.00 to 1.00 (n = 3) | 0 |

The goal is used only in the final selection, so ε-mode misses a just-inside goal exactly when its time lost on the out-of-reach goal (same athlete, same scale) exceeds the 20-second margin. The just_inside count is not an independent result.

**All rows.**

| athlete | goal | ε scale | goal time | t* | brute force: qualified, time, sessions | ε: qualified, time, sessions | ε time − brute-force time (s) | cost ratio (ε / brute force) | brute force run time | ε run time | note |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trained | far | 0.25 | 19314.0 s | 19914.0 s | no, 19914.0 s, 4 sessions | no, 19918.1 s, 4 sessions | 4.1 s | — | 0.513 s | 0.0414 s |  |
| trained | far | 0.5 | 19314.0 s | 19914.0 s | no, 19914.0 s, 4 sessions | no, 19918.6 s, 4 sessions | 4.6 s | — | 0.513 s | 0.0221 s |  |
| trained | far | 1 | 19314.0 s | 19914.0 s | no, 19914.0 s, 4 sessions | no, 19918.5 s, 4 sessions | 4.5 s | — | 0.513 s | 0.0181 s |  |
| trained | far | 2 | 19314.0 s | 19914.0 s | no, 19914.0 s, 4 sessions | no, 19926.3 s, 4 sessions | 12.3 s | — | 0.513 s | 0.0172 s |  |
| trained | just_inside | 0.25 | 19934.0 s | 19914.0 s | yes, 19926.3 s, 4 sessions | yes, 19926.3 s, 4 sessions | 0.0 s | 1.00 | 0.561 s | 0.0126 s |  |
| trained | just_inside | 0.5 | 19934.0 s | 19914.0 s | yes, 19926.3 s, 4 sessions | yes, 19926.3 s, 4 sessions | 0.0 s | 1.00 | 0.561 s | 0.00756 s |  |
| trained | just_inside | 1 | 19934.0 s | 19914.0 s | yes, 19926.3 s, 4 sessions | yes, 19926.3 s, 4 sessions | 0.0 s | 1.00 | 0.561 s | 0.00795 s |  |
| trained | just_inside | 2 | 19934.0 s | 19914.0 s | yes, 19926.3 s, 4 sessions | yes, 19926.3 s, 4 sessions | 0.0 s | 1.00 | 0.561 s | 0.0286 s |  |
| trained | eps_reachable | 0.25 | 19923.1 s | 19914.0 s | yes, 19922.7 s, 4 sessions | yes, 19918.1 s, 4 sessions | -4.6 s | 1.04 | 0.561 s | 0.0253 s |  |
| trained | eps_reachable | 0.5 | 19923.6 s | 19914.0 s | yes, 19922.7 s, 4 sessions | yes, 19918.6 s, 4 sessions | -4.1 s | 1.05 | 0.521 s | 0.0183 s |  |
| trained | eps_reachable | 1 | 19923.5 s | 19914.0 s | yes, 19922.7 s, 4 sessions | yes, 19918.5 s, 4 sessions | -4.1 s | 1.04 | 0.521 s | 0.0182 s |  |
| trained | eps_reachable | 2 | 19931.3 s | 19914.0 s | yes, 19926.3 s, 4 sessions | yes, 19926.3 s, 4 sessions | 0.0 s | 1.00 | 0.581 s | 0.0189 s |  |
| trained | easy | 0.25 | 20514.0 s | 19914.0 s | yes, 20038.6 s, 4 sessions | yes, 20038.6 s, 4 sessions | 0.0 s | 1.00 | 0.583 s | 0.0144 s |  |
| trained | easy | 0.5 | 20514.0 s | 19914.0 s | yes, 20038.6 s, 4 sessions | yes, 20038.6 s, 4 sessions | 0.0 s | 1.00 | 0.583 s | 0.00906 s |  |
| trained | easy | 1 | 20514.0 s | 19914.0 s | yes, 20038.6 s, 4 sessions | yes, 20038.6 s, 4 sessions | 0.0 s | 1.00 | 0.583 s | 0.00819 s |  |
| trained | easy | 2 | 20514.0 s | 19914.0 s | yes, 20038.6 s, 4 sessions | yes, 20038.6 s, 4 sessions | 0.0 s | 1.00 | 0.583 s | 0.00990 s |  |
| untrained | far | 0.25 | 21069.9 s | 21669.9 s | no, 21669.9 s, 1 sessions | no, 21669.9 s, 1 sessions | 0.0 s | — | 0.00350 s | 0.0482 s |  |
| untrained | far | 0.5 | 21069.9 s | 21669.9 s | no, 21669.9 s, 1 sessions | no, 21669.9 s, 1 sessions | 0.0 s | — | 0.00350 s | 0.0155 s |  |
| untrained | far | 1 | 21069.9 s | 21669.9 s | no, 21669.9 s, 1 sessions | no, 21669.9 s, 1 sessions | 0.0 s | — | 0.00350 s | 0.0132 s |  |
| untrained | far | 2 | 21069.9 s | 21669.9 s | no, 21669.9 s, 1 sessions | no, 21669.9 s, 1 sessions | 0.0 s | — | 0.00350 s | 0.0129 s |  |
| untrained | just_inside | 0.25 | 21689.9 s | 21669.9 s | yes, 21686.2 s, 1 sessions | yes, 21669.9 s, 1 sessions | -16.3 s | 1.15 | 0.00235 s | 0.0333 s |  |
| untrained | just_inside | 0.5 | 21689.9 s | 21669.9 s | yes, 21686.2 s, 1 sessions | yes, 21686.2 s, 1 sessions | 0.0 s | 1.00 | 0.00235 s | 0.0144 s |  |
| untrained | just_inside | 1 | 21689.9 s | 21669.9 s | yes, 21686.2 s, 1 sessions | yes, 21669.9 s, 1 sessions | -16.3 s | 1.15 | 0.00235 s | 0.0130 s |  |
| untrained | just_inside | 2 | 21689.9 s | 21669.9 s | yes, 21686.2 s, 1 sessions | yes, 21669.9 s, 1 sessions | -16.3 s | 1.15 | 0.00235 s | 0.0129 s |  |
| untrained | eps_reachable | 0.25 | 21674.9 s | 21669.9 s | yes, 21674.1 s, 1 sessions | yes, 21669.9 s, 1 sessions | -4.2 s | 1.03 | 0.00247 s | 0.0139 s |  |
| untrained | eps_reachable | 0.5 | 21674.9 s | 21669.9 s | yes, 21674.1 s, 1 sessions | yes, 21669.9 s, 1 sessions | -4.2 s | 1.03 | 0.00249 s | 0.0128 s |  |
| untrained | eps_reachable | 1 | 21674.9 s | 21669.9 s | yes, 21674.1 s, 1 sessions | yes, 21669.9 s, 1 sessions | -4.2 s | 1.03 | 0.00252 s | 0.0133 s |  |
| untrained | eps_reachable | 2 | 21674.9 s | 21669.9 s | yes, 21674.1 s, 1 sessions | yes, 21669.9 s, 1 sessions | -4.2 s | 1.03 | 0.00233 s | 0.0136 s |  |
| untrained | easy | 0.25 | 22269.9 s | 21669.9 s | yes, 21718.5 s, 1 sessions | yes, 21718.5 s, 1 sessions | 0.0 s | 1.00 | 0.00225 s | 0.00672 s |  |
| untrained | easy | 0.5 | 22269.9 s | 21669.9 s | yes, 21718.5 s, 1 sessions | yes, 21718.5 s, 1 sessions | 0.0 s | 1.00 | 0.00225 s | 0.00602 s |  |
| untrained | easy | 1 | 22269.9 s | 21669.9 s | yes, 21718.5 s, 1 sessions | yes, 21718.5 s, 1 sessions | 0.0 s | 1.00 | 0.00225 s | 0.00571 s |  |
| untrained | easy | 2 | 22269.9 s | 21669.9 s | yes, 21718.5 s, 1 sessions | yes, 21718.5 s, 1 sessions | 0.0 s | 1.00 | 0.00225 s | 0.00600 s |  |
| heavy | far | 0.25 | 19342.0 s | 19942.0 s | no, 19942.0 s, 7 sessions | no, 19942.0 s, 7 sessions | 0.0 s | — | 4.97 s | 0.0419 s |  |
| heavy | far | 0.5 | 19342.0 s | 19942.0 s | no, 19942.0 s, 7 sessions | no, 19942.0 s, 7 sessions | 0.0 s | — | 4.97 s | 0.0211 s |  |
| heavy | far | 1 | 19342.0 s | 19942.0 s | no, 19942.0 s, 7 sessions | no, 19942.0 s, 7 sessions | 0.0 s | — | 4.97 s | 0.0213 s |  |
| heavy | far | 2 | 19342.0 s | 19942.0 s | no, 19942.0 s, 7 sessions | no, 19942.0 s, 7 sessions | 0.0 s | — | 4.97 s | 0.0272 s |  |
| heavy | just_inside | 0.25 | 19962.0 s | 19942.0 s | yes, 19950.5 s, 7 sessions | yes, 19950.5 s, 7 sessions | 0.0 s | 1.00 | 3.13 s | 0.00698 s |  |
| heavy | just_inside | 0.5 | 19962.0 s | 19942.0 s | yes, 19950.5 s, 7 sessions | yes, 19950.5 s, 7 sessions | 0.0 s | 1.00 | 3.13 s | 0.00534 s |  |
| heavy | just_inside | 1 | 19962.0 s | 19942.0 s | yes, 19950.5 s, 7 sessions | yes, 19950.5 s, 7 sessions | 0.0 s | 1.00 | 3.13 s | 0.00500 s |  |
| heavy | just_inside | 2 | 19962.0 s | 19942.0 s | yes, 19950.5 s, 7 sessions | yes, 19950.5 s, 7 sessions | 0.0 s | 1.00 | 3.13 s | 0.00468 s |  |
| heavy | eps_reachable | 0.25 | 19947.0 s | 19942.0 s | yes, 19946.0 s, 7 sessions | yes, 19942.0 s, 7 sessions | -4.0 s | 1.00 | 4.19 s | 0.00929 s |  |
| heavy | eps_reachable | 0.5 | 19947.0 s | 19942.0 s | yes, 19946.0 s, 7 sessions | yes, 19942.0 s, 7 sessions | -4.0 s | 1.00 | 4.40 s | 0.00863 s |  |
| heavy | eps_reachable | 1 | 19947.0 s | 19942.0 s | yes, 19946.0 s, 7 sessions | yes, 19942.0 s, 7 sessions | -4.0 s | 1.00 | 4.37 s | 0.00796 s |  |
| heavy | eps_reachable | 2 | 19947.0 s | 19942.0 s | yes, 19946.0 s, 7 sessions | yes, 19942.0 s, 7 sessions | -4.0 s | 1.00 | 4.51 s | 0.0147 s |  |
| heavy | easy | 0.25 | 20542.0 s | 19942.0 s | yes, 19950.5 s, 7 sessions | yes, 19950.5 s, 7 sessions | 0.0 s | 1.00 | 3.50 s | 0.0105 s |  |
| heavy | easy | 0.5 | 20542.0 s | 19942.0 s | yes, 19950.5 s, 7 sessions | yes, 19950.5 s, 7 sessions | 0.0 s | 1.00 | 3.50 s | 0.00858 s |  |
| heavy | easy | 1 | 20542.0 s | 19942.0 s | yes, 19950.5 s, 7 sessions | yes, 19950.5 s, 7 sessions | 0.0 s | 1.00 | 3.50 s | 0.00717 s |  |
| heavy | easy | 2 | 20542.0 s | 19942.0 s | yes, 19950.5 s, 7 sessions | yes, 19950.5 s, 7 sessions | 0.0 s | 1.00 | 3.50 s | 0.00727 s |  |

The column "ε time − brute-force time (s)" compares the two engines' schedules for the same goal. On a `far` row brute force's time is the best achievable time, so the value is the time ε-mode lost. On the other rows brute force returns the cheapest schedule that meets the goal, not the fastest; a negative value there means ε-mode's schedule was faster than that one, at a higher cost wherever the cost ratio is above 1, and is not a gain.

### ε-mode vs exact mode on ToyModel instances

The ToyModel is a search test model, so this part shows how ε-merging behaves in the search and says nothing about PhysioModelV1 plans. Exact mode is the truth in this part. Each row solves one toy instance in exact mode and in ε-mode, in one fresh process.

ε scales used and the box sizes they stand for: scale 0.5 = boxes: fitness 1, fatigue 1; scale 1 = boxes: fitness 2, fatigue 2; scale 2 = boxes: fitness 4, fatigue 4 (fitness and fatigue in the ToyModel's own units).

| days | workouts (K) | ε scale (box sizes) | exact: qualified, cost, time | ε: qualified, cost, time | cost ratio (ε / exact) | ε time − exact time (s) | exact run time | ε run time | exact max labels | ε max labels | same schedule | truth violated | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 14 | 6 | 0.5 (boxes: fitness 1, fatigue 1) | yes, 22, 19640.0 s | yes, 22, 19640.0 s | 1.00 | 0.0 s | 0.0321 s | 0.159 s | 352 | 2,241 | no | no |  |
| 14 | 6 | 1 (boxes: fitness 2, fatigue 2) | yes, 22, 19640.0 s | yes, 23, 19630.0 s | 1.05 | -10.0 s | 0.0320 s | 0.0419 s | 352 | 669 | no | no |  |
| 14 | 6 | 2 (boxes: fitness 4, fatigue 4) | yes, 22, 19640.0 s | yes, 25, 19570.0 s | 1.14 | -70.0 s | 0.0342 s | 0.0137 s | 352 | 208 | no | no |  |
| 28 | 6 | 0.5 (boxes: fitness 1, fatigue 1) | yes, 28, 19640.0 s | yes, 28, 19640.0 s | 1.00 | 0.0 s | 0.173 s | 0.702 s | 648 | 3,712 | yes | no |  |
| 28 | 6 | 1 (boxes: fitness 2, fatigue 2) | yes, 28, 19640.0 s | yes, 31, 19630.0 s | 1.11 | -10.0 s | 0.171 s | 0.196 s | 648 | 1,099 | no | no |  |
| 28 | 6 | 2 (boxes: fitness 4, fatigue 4) | yes, 28, 19640.0 s | yes, 34, 19610.0 s | 1.21 | -30.0 s | 0.172 s | 0.0491 s | 648 | 317 | no | no |  |
| 56 | 6 | 0.5 (boxes: fitness 1, fatigue 1) | yes, 36, 19640.0 s | yes, 36, 19640.0 s | 1.00 | 0.0 s | 0.627 s | 1.94 s | 760 | 4,212 | yes | no |  |
| 56 | 6 | 1 (boxes: fitness 2, fatigue 2) | yes, 36, 19640.0 s | yes, 39, 19630.0 s | 1.08 | -10.0 s | 0.597 s | 0.506 s | 760 | 1,290 | no | no |  |
| 56 | 6 | 2 (boxes: fitness 4, fatigue 4) | yes, 36, 19640.0 s | yes, 42, 19610.0 s | 1.17 | -30.0 s | 0.626 s | 0.133 s | 760 | 381 | no | no |  |

Cost ratio: ε-mode's total cost over exact mode's, when both qualified and exact mode's cost is not zero (otherwise "—"). A row is a truth violation when ε-mode qualified and exact mode did not, or both qualified and ε-mode's cost was lower. When exact mode qualified it returned the cheapest schedule that meets the goal, not the fastest, so a negative "ε time − exact time" on such a row means ε-mode's schedule was faster than that one and is not a gain.

## 5. Plan diagnostics for the reference athlete

Profile profile_703.json: 111 days in 16 calendar weeks. ε scale used: 1; retries: 0. One plan, one run: 261 s, peak memory 1597 MB (whole measuring process). The run time is the whole of make_plan: preparing the inputs, the search, any retries and the replay check.
Spec latency target (a 16-week block in about one minute, 60 s): this plan's block is 16 calendar weeks (111 days); make_plan took 261 s, target not met.
Predicted finish 19512.6 s; goal 18000.0 s; starting estimate (each sport's split at its day-0 z, which is the potential its benchmark or the missing-benchmark rule gives, less the training deficit and the race-day carry-over, plus the median transition times) 19413.6 s; goal not met.

| week starting | hours | ceiling hours | sessions |
|---|---|---|---|
| 2027-01-04 | 9.5 | 10.0 | 7 |
| 2027-01-11 | 10.0 | 10.0 | 7 |
| 2027-01-18 | 9.8 | 10.0 | 7 |
| 2027-01-25 | 10.0 | 10.0 | 7 |
| 2027-02-01 | 9.5 | 10.0 | 7 |
| 2027-02-08 | 9.8 | 10.0 | 7 |
| 2027-02-15 | 10.0 | 10.0 | 6 |
| 2027-02-22 | 10.0 | 10.0 | 7 |
| 2027-03-01 | 10.0 | 10.0 | 6 |
| 2027-03-08 | 9.8 | 10.0 | 6 |
| 2027-03-15 | 10.0 | 10.0 | 5 |
| 2027-03-22 | 10.0 | 10.0 | 6 |
| 2027-03-29 | 10.0 | 10.0 | 7 |
| 2027-04-05 | 10.0 | 10.0 | 6 |
| 2027-04-12 | 9.8 | 10.0 | 5 |
| 2027-04-19 | 2.8 | 10.0 | 2 |

Share of training minutes by sport: swim 25.5%, bike 58.2%, run 16.3%.

Taper: final week 2.8 h against a peak week of 10.0 h (fraction 0.275). The reporting threshold is 0.6: a plan is reported as tapering when the final week's hours are below that fraction of the peak week's. Taper present by that rule.
The final week is partial: it has 6 days, not 7.
Longest run of rest days: 3; longest run of days without rest: 42.
Acute:chronic ratio (spec §6.3; each day's largest over the fatigue components): largest 1.484; days at the cap (ratio ≥ 0.99 × acwr_max = 1.485): 0; days above acwr_soft (1.3): 23.

## 6. Training-load regression cases: the acute:chronic ratio

The athletes of the training-load rules design (defined in `benchmarks/load_rules.py`, the cases of `tests/integration/test_training_rules.py`), each planned once in a fresh process with the production configuration at ε scale 2, as the API plans them. Each day's ratio is the largest acute:chronic ratio over the fatigue components (spec §6.3): the fatigue after the day over the steady-state fatigue of the chronic load before it, or acwr_floor if larger. A day is counted at the cap when its ratio is at least 0.99 × acwr_max (1.5), i.e. ≥ 1.485; the soft cost starts above acwr_soft (1.3). Run time is make_plan plus preparing the inputs again for the ratio replay.

| athlete | predicted finish | goal met | total hours | largest ratio | days at the cap | days above acwr_soft | run time |
|---|---|---|---|---|---|---|---|
| marathon | 13800.8 s | no | 118 | 1.493 | 3 | 15 | 0.616 s |
| beginner | 25821.6 s | no | 132.25 | 1.498 | 14 | 62 | 23.4 s |
| 70.3 | 19554.1 s | no | 149.5 | 1.491 | 2 | 9 | 12.9 s |
| impossible | 6812.0 s | no | 78 | 1.482 | 0 | 19 | 0.368 s |
| high volume | 19979.2 s | no | 155 | 1.340 | 0 | 2 | 4.39 s |

3 of 5 plans reach the 1.5 cap: at least one day at the cap as defined above.

## What these numbers do not show

- Every model parameter is an unfitted placeholder (see model_provenance), so section 5 describes the machinery, not good training.
- Run times are single runs on one machine; they are not averaged and vary between runs.
- Section 4's first part uses brute force as the truth, so it covers only a block of 8 training days with 5 workouts. It says nothing measured about the ε gap on full-length PhysioModelV1 blocks.
- The spec's latency target (a 16-week block in about a minute) is compared in section 5 against one measured make_plan run; nothing here is extrapolated.
- Section 4's first part measures 3 athletes that differ only in recent training volume, on one 8-day block with 5 workouts. It supports no rate, no claim about 16-week blocks, and no claim that a finer scale is always better.
- Peak memory is the whole measuring process, not the search alone.

Every predicted time here is computed against the synthetic fixture's field of finishers, not real race results.
