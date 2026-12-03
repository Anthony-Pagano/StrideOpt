# StrideOpt benchmark report

- Commit: 3bb951c
- Date: 2026-12-03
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
| 56 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 63.3 s | 1348 MB | 134,096 | 2,409,186 |
| 84 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 145 s | 1579 MB | 160,851 | 5,238,741 |
| 112 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 221 s | 1675 MB | 168,278 | 8,336,888 |
| 140 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 309 s | 1713 MB | 173,086 | 11,547,364 |
| 168 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 403 s | 1753 MB | 174,307 | 14,803,405 |
| 56 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | the same process without the search | no search | 65 MB | — | — |

Linear fit over 5 finished runs: run time ≈ -109 s + 3.01 s · days, R² = 0.998. It describes these points only and is not extrapolated.

The 112-day row is a 16-week block; its run time is the search alone.

**Toy model**

| days | workouts (K) | engine | run time | peak memory | max labels | total labels |
|---|---|---|---|---|---|---|
| 56 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 3.95 s | 74 MB | 4,221 | 110,206 |
| 84 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 6.15 s | 75 MB | 4,221 | 175,674 |
| 112 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 7.37 s | 75 MB | 4,221 | 241,142 |
| 140 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 9.52 s | 75 MB | 4,221 | 306,610 |
| 168 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 13.2 s | 76 MB | 4,221 | 372,078 |
| 56 | 9 | the same process without the search | no search | 64 MB | — | — |

Linear fit over 5 finished runs: run time ≈ -0.697 s + 0.0780 s · days, R² = 0.965. It describes these points only and is not extrapolated.

## 2. Run time against catalogue size

PhysioModelV1, block length fixed, the number of workouts offered (K) varied. An instance with K workouts holds rest plus K − 1 workouts taken round-robin across the catalogue's sports, in catalogue order within each sport; the column "workouts by sport" gives what each run actually had.

| workouts (K) | workouts by sport | days | engine | run time | peak memory | max labels | total labels |
|---|---|---|---|---|---|---|---|
| 5 | rest 1, bike 1, run 1, swim 1, brick 1 | 28 | batch ε-mode, ε scale 1 | 0.0684 s | 67 MB | 1,128 | 7,941 |
| 10 | rest 1, bike 3, run 2, swim 2, brick 2 | 28 | batch ε-mode, ε scale 1 | 0.438 s | 85 MB | 7,510 | 47,736 |
| 20 | rest 1, bike 6, run 5, swim 5, brick 3 | 28 | batch ε-mode, ε scale 1 | 4.13 s | 285 MB | 44,880 | 319,159 |
| 30 | rest 1, bike 9, run 9, swim 8, brick 3 | 28 | batch ε-mode, ε scale 1 | 6.22 s | 422 MB | 52,068 | 398,954 |
| 41 | rest 1, bike 15, run 13, swim 9, brick 3 | 28 | batch ε-mode, ε scale 1 | 9.93 s | 594 MB | 56,872 | 433,532 |

## 3. Speed-up

Each ratio is a single comparison on the stated instance and says nothing about other instances.

**toy_exact_vs_brute_force**

- Engine A: brute force (toy model, 7 days, K = 9). Schedules that passed every rule (schedules_evaluated): 2,861,258; size of the full space K^D = 9^7 = 4,782,969.
- Engine B: exact mode (toy model, 7 days, K = 9).
- On this instance, engine A took 17.6 s and engine B took 0.0103 s (A/B = 1720).
- Engine B was faster than engine A on this instance.
- Compared: qualified flag, total cost and predicted time (cost and time to a relative 1e-09); the two engines agreed on them.
- Their schedules differed.

**physio_exact_vs_brute_force**

- Engine A: brute force (physio model, 6 days, K = 5, workouts by sport: rest 1, bike 1, run 1, swim 1, brick 1). Schedules that passed every rule (schedules_evaluated): 15,625; size of the full space K^D = 5^6 = 15,625.
- Engine B: exact mode (physio model, 6 days, K = 5, workouts by sport: rest 1, bike 1, run 1, swim 1, brick 1).
- On this instance, engine A took 0.695 s and engine B took 14.1 s (A/B = 0.0494).
- Engine B (exact mode) was slower than engine A on this instance; this is not a speed-up.
- Exact mode's largest layer held 15,433 labels; brute force evaluated 15,625 schedules. On this instance dominance pruning removed too few labels to pay for its own cost.
- Compared: qualified flag, total cost and predicted time (cost and time to a relative 1e-09); the two engines agreed on them.
- Their schedules were identical.

**physio_batch_vs_reference**

- Engine A: reference ε-mode, ε scale 1 (physio model, 14 days, K = 41, workouts by sport: rest 1, bike 15, run 13, swim 9, brick 3).
- Engine B: batch ε-mode, ε scale 1 (physio model, 14 days, K = 41, workouts by sport: rest 1, bike 15, run 13, swim 9, brick 3).
- On this instance, engine A took 32.2 s and engine B took 1.62 s (A/B = 19.8).
- Engine B was faster than engine A on this instance.
- The two engines returned the same answer: identical schedules, and the same qualified flag, total cost and predicted time (cost and time to a relative 1e-09).

## 4. ε-mode against the optimum

Two parts: ε-mode against brute force on small PhysioModelV1 blocks, and ε-mode against exact mode on ToyModel instances (decision M4-9).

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
| 0.25 | 13.4 s | 10.6 s to 13.4 s | 1.00 to 1.12 (n = 3) | 1.02 to 1.12 (n = 3) | 0 of 3 | 1.00 to 1.00 (n = 3) | 0 |
| 0.5 | 33.0 s | 13.4 s to 33.0 s | 1.00 to 1.12 (n = 3) | 1.05 to 1.12 (n = 2) | 1 of 3 | 1.00 to 1.00 (n = 3) | 0 |
| 1 | 67.5 s | 33.0 s to 67.5 s | 1.00 to 1.85 (n = 3) | ε never qualified | 3 of 3 | 1.00 to 1.00 (n = 3) | 0 |
| 2 | 201.8 s | 33.0 s to 201.8 s | 1.00 to 2.34 (n = 3) | ε never qualified | 3 of 3 | 1.00 to 1.00 (n = 3) | 0 |

The goal is used only in the final selection, so ε-mode misses a just-inside goal exactly when its time lost on the out-of-reach goal (same athlete, same scale) exceeds the 20-second margin. The just_inside count is not an independent result.

**All rows.**

| athlete | goal | ε scale | goal time | t* | brute force: qualified, time, sessions | ε: qualified, time, sessions | ε time − brute-force time (s) | cost ratio (ε / brute force) | brute force run time | ε run time | note |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trained | far | 0.25 | 19289.8 s | 19889.8 s | no, 19889.8 s, 5 sessions | no, 19903.2 s, 5 sessions | 13.4 s | — | 15.8 s | 0.116 s |  |
| trained | far | 0.5 | 19289.8 s | 19889.8 s | no, 19889.8 s, 5 sessions | no, 19903.2 s, 5 sessions | 13.4 s | — | 15.8 s | 0.0280 s |  |
| trained | far | 1 | 19289.8 s | 19889.8 s | no, 19889.8 s, 5 sessions | no, 19942.4 s, 7 sessions | 52.6 s | — | 15.8 s | 0.0119 s |  |
| trained | far | 2 | 19289.8 s | 19889.8 s | no, 19889.8 s, 5 sessions | no, 19929.7 s, 7 sessions | 39.9 s | — | 15.8 s | 0.0132 s |  |
| trained | just_inside | 0.25 | 19909.8 s | 19889.8 s | yes, 19908.0 s, 3 sessions | yes, 19903.2 s, 5 sessions | -4.7 s | 1.12 | 14.0 s | 0.0934 s |  |
| trained | just_inside | 0.5 | 19909.8 s | 19889.8 s | yes, 19908.0 s, 3 sessions | yes, 19903.2 s, 5 sessions | -4.7 s | 1.12 | 14.0 s | 0.0191 s |  |
| trained | just_inside | 1 | 19909.8 s | 19889.8 s | yes, 19908.0 s, 3 sessions | no, 19942.4 s, 7 sessions | 34.5 s | — | 14.0 s | 0.00909 s |  |
| trained | just_inside | 2 | 19909.8 s | 19889.8 s | yes, 19908.0 s, 3 sessions | no, 19929.7 s, 7 sessions | 21.7 s | — | 14.0 s | 0.00837 s |  |
| trained | eps_reachable | 0.25 | 19908.2 s | 19889.8 s | yes, 19908.0 s, 3 sessions | yes, 19903.2 s, 5 sessions | -4.7 s | 1.12 | 16.1 s | 0.0782 s |  |
| trained | eps_reachable | 0.5 | 19908.2 s | 19889.8 s | yes, 19908.0 s, 3 sessions | yes, 19903.2 s, 5 sessions | -4.7 s | 1.12 | 13.8 s | 0.0231 s |  |
| trained | eps_reachable | 1 | 19947.4 s | 19889.8 s | yes, 19945.5 s, 2 sessions | yes, 19945.7 s, 7 sessions | 0.2 s | 1.85 | 15.8 s | 0.0110 s |  |
| trained | eps_reachable | 2 | 19934.7 s | 19889.8 s | yes, 19933.4 s, 2 sessions | yes, 19929.7 s, 7 sessions | -3.8 s | 1.64 | 16.4 s | 0.0109 s |  |
| trained | easy | 0.25 | 20489.8 s | 19889.8 s | yes, 19985.8 s, 1 sessions | yes, 19985.8 s, 1 sessions | 0.0 s | 1.00 | 15.9 s | 0.137 s |  |
| trained | easy | 0.5 | 20489.8 s | 19889.8 s | yes, 19985.8 s, 1 sessions | yes, 19985.8 s, 1 sessions | 0.0 s | 1.00 | 15.9 s | 0.0443 s |  |
| trained | easy | 1 | 20489.8 s | 19889.8 s | yes, 19985.8 s, 1 sessions | yes, 19985.8 s, 1 sessions | 0.0 s | 1.00 | 15.9 s | 0.0240 s |  |
| trained | easy | 2 | 20489.8 s | 19889.8 s | yes, 19985.8 s, 1 sessions | yes, 19985.8 s, 1 sessions | 0.0 s | 1.00 | 15.9 s | 0.0144 s |  |
| untrained | far | 0.25 | 20558.4 s | 21158.4 s | no, 21158.4 s, 8 sessions | no, 21169.7 s, 8 sessions | 11.3 s | — | 14.5 s | 0.153 s |  |
| untrained | far | 0.5 | 20558.4 s | 21158.4 s | no, 21158.4 s, 8 sessions | no, 21173.7 s, 8 sessions | 15.3 s | — | 14.5 s | 0.0352 s |  |
| untrained | far | 1 | 20558.4 s | 21158.4 s | no, 21158.4 s, 8 sessions | no, 21225.9 s, 7 sessions | 67.5 s | — | 14.5 s | 0.00979 s |  |
| untrained | far | 2 | 20558.4 s | 21158.4 s | no, 21158.4 s, 8 sessions | no, 21360.2 s, 7 sessions | 201.8 s | — | 14.5 s | 0.00637 s |  |
| untrained | just_inside | 0.25 | 21178.4 s | 21158.4 s | yes, 21177.9 s, 7 sessions | yes, 21169.7 s, 8 sessions | -8.3 s | 1.10 | 12.6 s | 0.168 s |  |
| untrained | just_inside | 0.5 | 21178.4 s | 21158.4 s | yes, 21177.9 s, 7 sessions | yes, 21175.7 s, 8 sessions | -2.3 s | 1.05 | 12.6 s | 0.0418 s |  |
| untrained | just_inside | 1 | 21178.4 s | 21158.4 s | yes, 21177.9 s, 7 sessions | no, 21225.9 s, 7 sessions | 48.0 s | — | 12.6 s | 0.0123 s |  |
| untrained | just_inside | 2 | 21178.4 s | 21158.4 s | yes, 21177.9 s, 7 sessions | no, 21360.2 s, 7 sessions | 182.2 s | — | 12.6 s | 0.00819 s |  |
| untrained | eps_reachable | 0.25 | 21174.7 s | 21158.4 s | yes, 21174.1 s, 7 sessions | yes, 21169.7 s, 8 sessions | -4.5 s | 1.09 | 12.5 s | 0.200 s |  |
| untrained | eps_reachable | 0.5 | 21178.7 s | 21158.4 s | yes, 21177.9 s, 7 sessions | yes, 21175.7 s, 8 sessions | -2.3 s | 1.05 | 11.9 s | 0.0359 s |  |
| untrained | eps_reachable | 1 | 21230.9 s | 21158.4 s | yes, 21230.9 s, 7 sessions | yes, 21225.9 s, 7 sessions | -4.9 s | 1.33 | 12.8 s | 0.0326 s |  |
| untrained | eps_reachable | 2 | 21365.2 s | 21158.4 s | yes, 21362.8 s, 4 sessions | yes, 21360.2 s, 7 sessions | -2.6 s | 2.34 | 14.4 s | 0.00929 s |  |
| untrained | easy | 0.25 | 21758.4 s | 21158.4 s | yes, 21643.4 s, 1 sessions | yes, 21643.4 s, 1 sessions | 0.0 s | 1.00 | 10.4 s | 0.179 s |  |
| untrained | easy | 0.5 | 21758.4 s | 21158.4 s | yes, 21643.4 s, 1 sessions | yes, 21643.4 s, 1 sessions | 0.0 s | 1.00 | 10.4 s | 0.0477 s |  |
| untrained | easy | 1 | 21758.4 s | 21158.4 s | yes, 21643.4 s, 1 sessions | yes, 21643.4 s, 1 sessions | 0.0 s | 1.00 | 10.4 s | 0.0130 s |  |
| untrained | easy | 2 | 21758.4 s | 21158.4 s | yes, 21643.4 s, 1 sessions | yes, 21643.4 s, 1 sessions | 0.0 s | 1.00 | 10.4 s | 0.00840 s |  |
| heavy | far | 0.25 | 19222.4 s | 19822.4 s | no, 19822.4 s, 1 sessions | no, 19833.0 s, 1 sessions | 10.6 s | — | 12.2 s | 0.0500 s |  |
| heavy | far | 0.5 | 19222.4 s | 19822.4 s | no, 19822.4 s, 1 sessions | no, 19855.4 s, 1 sessions | 33.0 s | — | 12.2 s | 0.0135 s |  |
| heavy | far | 1 | 19222.4 s | 19822.4 s | no, 19822.4 s, 1 sessions | no, 19855.4 s, 1 sessions | 33.0 s | — | 12.2 s | 0.00930 s |  |
| heavy | far | 2 | 19222.4 s | 19822.4 s | no, 19822.4 s, 1 sessions | no, 19855.4 s, 1 sessions | 33.0 s | — | 12.2 s | 0.00817 s |  |
| heavy | just_inside | 0.25 | 19842.4 s | 19822.4 s | yes, 19839.6 s, 1 sessions | yes, 19833.8 s, 1 sessions | -5.8 s | 1.02 | 11.4 s | 0.0615 s |  |
| heavy | just_inside | 0.5 | 19842.4 s | 19822.4 s | yes, 19839.6 s, 1 sessions | no, 19855.4 s, 1 sessions | 15.8 s | — | 11.4 s | 0.0173 s |  |
| heavy | just_inside | 1 | 19842.4 s | 19822.4 s | yes, 19839.6 s, 1 sessions | no, 19855.4 s, 1 sessions | 15.8 s | — | 11.4 s | 0.0109 s |  |
| heavy | just_inside | 2 | 19842.4 s | 19822.4 s | yes, 19839.6 s, 1 sessions | no, 19855.4 s, 1 sessions | 15.8 s | — | 11.4 s | 0.00778 s |  |
| heavy | eps_reachable | 0.25 | 19838.0 s | 19822.4 s | yes, 19833.8 s, 1 sessions | yes, 19833.8 s, 1 sessions | 0.0 s | 1.00 | 8.74 s | 0.0413 s |  |
| heavy | eps_reachable | 0.5 | 19860.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 11.5 s | 0.0157 s |  |
| heavy | eps_reachable | 1 | 19860.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 11.3 s | 0.00884 s |  |
| heavy | eps_reachable | 2 | 19860.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 9.04 s | 0.00672 s |  |
| heavy | easy | 0.25 | 20422.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 10.5 s | 0.0405 s |  |
| heavy | easy | 0.5 | 20422.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 10.5 s | 0.0113 s |  |
| heavy | easy | 1 | 20422.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 10.5 s | 0.00764 s |  |
| heavy | easy | 2 | 20422.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 10.5 s | 0.00507 s |  |

The column "ε time − brute-force time (s)" compares the two engines' schedules for the same goal. On a `far` row brute force's time is the best achievable time, so the value is the time ε-mode lost. On the other rows brute force returns the cheapest schedule that meets the goal, not the fastest; a negative value there means ε-mode's schedule was faster than that one, at a higher cost wherever the cost ratio is above 1, and is not a gain.

### ε-mode vs exact mode on ToyModel instances

The ToyModel is a search test model, so this part shows how ε-merging behaves in the search and says nothing about PhysioModelV1 plans. Exact mode is the truth in this part. Each row solves one toy instance in exact mode and in ε-mode, in one fresh process.

ε scales used and the box sizes they stand for: scale 0.5 = boxes: fitness 1, fatigue 1; scale 1 = boxes: fitness 2, fatigue 2; scale 2 = boxes: fitness 4, fatigue 4 (fitness and fatigue in the ToyModel's own units).

| days | workouts (K) | ε scale (box sizes) | exact: qualified, cost, time | ε: qualified, cost, time | cost ratio (ε / exact) | ε time − exact time (s) | exact run time | ε run time | exact max labels | ε max labels | same schedule | truth violated | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 14 | 6 | 0.5 (boxes: fitness 1, fatigue 1) | yes, 22, 19640.0 s | yes, 22, 19640.0 s | 1.00 | 0.0 s | 0.0306 s | 0.144 s | 352 | 2,241 | no | no |  |
| 14 | 6 | 1 (boxes: fitness 2, fatigue 2) | yes, 22, 19640.0 s | yes, 23, 19630.0 s | 1.05 | -10.0 s | 0.0310 s | 0.0368 s | 352 | 669 | no | no |  |
| 14 | 6 | 2 (boxes: fitness 4, fatigue 4) | yes, 22, 19640.0 s | yes, 25, 19570.0 s | 1.14 | -70.0 s | 0.0365 s | 0.0134 s | 352 | 208 | no | no |  |
| 28 | 6 | 0.5 (boxes: fitness 1, fatigue 1) | yes, 28, 19640.0 s | yes, 28, 19640.0 s | 1.00 | 0.0 s | 0.176 s | 0.672 s | 648 | 3,712 | yes | no |  |
| 28 | 6 | 1 (boxes: fitness 2, fatigue 2) | yes, 28, 19640.0 s | yes, 31, 19630.0 s | 1.11 | -10.0 s | 0.175 s | 0.194 s | 648 | 1,099 | no | no |  |
| 28 | 6 | 2 (boxes: fitness 4, fatigue 4) | yes, 28, 19640.0 s | yes, 34, 19610.0 s | 1.21 | -30.0 s | 0.170 s | 0.0407 s | 648 | 317 | no | no |  |
| 56 | 6 | 0.5 (boxes: fitness 1, fatigue 1) | yes, 36, 19640.0 s | yes, 36, 19640.0 s | 1.00 | 0.0 s | 0.625 s | 2.11 s | 760 | 4,212 | yes | no |  |
| 56 | 6 | 1 (boxes: fitness 2, fatigue 2) | yes, 36, 19640.0 s | yes, 39, 19630.0 s | 1.08 | -10.0 s | 0.753 s | 0.622 s | 760 | 1,290 | no | no |  |
| 56 | 6 | 2 (boxes: fitness 4, fatigue 4) | yes, 36, 19640.0 s | yes, 42, 19610.0 s | 1.17 | -30.0 s | 0.764 s | 0.149 s | 760 | 381 | no | no |  |

Cost ratio: ε-mode's total cost over exact mode's, when both qualified and exact mode's cost is not zero (otherwise "—"). A row is a truth violation when ε-mode qualified and exact mode did not, or both qualified and ε-mode's cost was lower. When exact mode qualified it returned the cheapest schedule that meets the goal, not the fastest, so a negative "ε time − exact time" on such a row means ε-mode's schedule was faster than that one and is not a gain.

## 5. Plan diagnostics for the reference athlete

Profile profile_703.json: 111 days in 16 calendar weeks. ε scale used: 1; retries: 0. One plan, one run: 210 s, peak memory 1676 MB (whole measuring process). The run time is the whole of make_plan: preparing the inputs, the search, any retries and the replay check.
Spec latency target (a 16-week block in about one minute, 60 s): this plan's block is 16 calendar weeks (111 days); make_plan took 210 s, target not met.
Predicted finish 19593.2 s; goal 18000.0 s; starting estimate (each sport's split at its day-0 z, which is the potential its benchmark or the missing-benchmark rule gives, less the training deficit and the race-day carry-over, plus the median transition times) 19413.6 s; goal not met.

| week starting | hours | ceiling hours | sessions |
|---|---|---|---|
| 2027-01-04 | 0.8 | 10.0 | 1 |
| 2027-01-11 | 2.0 | 10.0 | 4 |
| 2027-01-18 | 7.8 | 10.0 | 7 |
| 2027-01-25 | 9.0 | 10.0 | 6 |
| 2027-02-01 | 9.2 | 10.0 | 7 |
| 2027-02-08 | 10.0 | 10.0 | 7 |
| 2027-02-15 | 10.0 | 10.0 | 5 |
| 2027-02-22 | 9.5 | 10.0 | 5 |
| 2027-03-01 | 10.0 | 10.0 | 6 |
| 2027-03-08 | 9.8 | 10.0 | 6 |
| 2027-03-15 | 10.0 | 10.0 | 7 |
| 2027-03-22 | 10.0 | 10.0 | 4 |
| 2027-03-29 | 10.0 | 10.0 | 5 |
| 2027-04-05 | 9.8 | 10.0 | 5 |
| 2027-04-12 | 9.5 | 10.0 | 6 |
| 2027-04-19 | 0.8 | 10.0 | 1 |

Share of training minutes by sport: swim 23.6%, bike 64.5%, run 11.9%.

Taper: final week 0.8 h against a peak week of 10.0 h (fraction 0.0750). The reporting threshold is 0.6: a plan is reported as tapering when the final week's hours are below that fraction of the peak week's. Taper present by that rule.
The final week is partial: it has 6 days, not 7.
Longest run of rest days: 6; longest run of days without rest: 20.

## What these numbers do not show

- Every model parameter is an unfitted placeholder (see model_provenance), so section 5 describes the machinery, not good training.
- Run times are single runs on one machine; they are not averaged and vary between runs.
- Section 4's first part uses brute force as the truth, so it covers only a block of 8 training days with 5 workouts. It says nothing measured about the ε gap on full-length PhysioModelV1 blocks.
- The spec's latency target (a 16-week block in about a minute) is compared in section 5 against one measured make_plan run; nothing here is extrapolated.
- Section 4's first part measures 3 athletes that differ only in recent training volume, on one 8-day block with 5 workouts. It supports no rate, no claim about 16-week blocks, and no claim that a finer scale is always better.
- Peak memory is the whole measuring process, not the search alone.

Every predicted time here is computed against the synthetic fixture's field of finishers, not real race results.
