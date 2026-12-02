# StrideOpt benchmark report

- Commit: 0ecb915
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
| 56 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 48.6 s | 1274 MB | 130,281 | 2,334,431 |
| 84 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 123 s | 1568 MB | 156,560 | 5,110,400 |
| 112 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 209 s | 1664 MB | 167,516 | 8,180,747 |
| 140 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 293 s | 1709 MB | 171,961 | 11,356,874 |
| 168 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | batch ε-mode, ε scale 1 | 400 s | 1731 MB | 172,215 | 14,571,334 |
| 56 | 41 | rest 1, bike 15, run 13, swim 9, brick 3 | the same process without the search | no search | 65 MB | — | — |

Linear fit over 5 finished runs: run time ≈ -135 s + 3.12 s · days, R² = 0.996. It describes these points only and is not extrapolated.

The 112-day row is a 16-week block; its run time is the search alone.

**Toy model**

| days | workouts (K) | engine | run time | peak memory | max labels | total labels |
|---|---|---|---|---|---|---|
| 56 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 3.89 s | 74 MB | 4,221 | 110,206 |
| 84 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 5.85 s | 75 MB | 4,221 | 175,674 |
| 112 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 7.48 s | 75 MB | 4,221 | 241,142 |
| 140 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 10.2 s | 75 MB | 4,221 | 306,610 |
| 168 | 9 | reference ε-mode, ε scale 1 (boxes: fitness 2, fatigue 2) | 12.6 s | 75 MB | 4,221 | 372,078 |
| 56 | 9 | the same process without the search | no search | 63 MB | — | — |

Linear fit over 5 finished runs: run time ≈ -0.687 s + 0.0775 s · days, R² = 0.992. It describes these points only and is not extrapolated.

## 2. Run time against catalogue size

PhysioModelV1, block length fixed, the number of workouts offered (K) varied. An instance with K workouts holds rest plus K − 1 workouts taken round-robin across the catalogue's sports, in catalogue order within each sport; the column "workouts by sport" gives what each run actually had.

| workouts (K) | workouts by sport | days | engine | run time | peak memory | max labels | total labels |
|---|---|---|---|---|---|---|---|
| 5 | rest 1, bike 1, run 1, swim 1, brick 1 | 28 | batch ε-mode, ε scale 1 | 0.0562 s | 67 MB | 930 | 7,097 |
| 10 | rest 1, bike 3, run 2, swim 2, brick 2 | 28 | batch ε-mode, ε scale 1 | 0.369 s | 85 MB | 7,171 | 47,381 |
| 20 | rest 1, bike 6, run 5, swim 5, brick 3 | 28 | batch ε-mode, ε scale 1 | 3.60 s | 283 MB | 44,177 | 308,762 |
| 30 | rest 1, bike 9, run 9, swim 8, brick 3 | 28 | batch ε-mode, ε scale 1 | 6.25 s | 420 MB | 51,845 | 400,704 |
| 41 | rest 1, bike 15, run 13, swim 9, brick 3 | 28 | batch ε-mode, ε scale 1 | 9.59 s | 580 MB | 55,271 | 422,467 |

## 3. Speed-up

Each ratio is a single comparison on the stated instance and says nothing about other instances.

**toy_exact_vs_brute_force**

- Engine A: brute force (toy model, 7 days, K = 9). Schedules that passed every rule (schedules_evaluated): 2,861,258; size of the full space K^D = 9^7 = 4,782,969.
- Engine B: exact mode (toy model, 7 days, K = 9).
- On this instance, engine A took 9.98 s and engine B took 0.0142 s (A/B = 703).
- Engine B was faster than engine A on this instance.
- Compared: qualified flag, total cost and predicted time (cost and time to a relative 1e-09); the two engines agreed on them.
- Their schedules differed.

**physio_exact_vs_brute_force**

- Engine A: brute force (physio model, 6 days, K = 5, workouts by sport: rest 1, bike 1, run 1, swim 1, brick 1). Schedules that passed every rule (schedules_evaluated): 15,625; size of the full space K^D = 5^6 = 15,625.
- Engine B: exact mode (physio model, 6 days, K = 5, workouts by sport: rest 1, bike 1, run 1, swim 1, brick 1).
- On this instance, engine A took 0.338 s and engine B took 10.3 s (A/B = 0.0329).
- Engine B (exact mode) was slower than engine A on this instance; this is not a speed-up.
- Exact mode's largest layer held 15,433 labels; brute force evaluated 15,625 schedules. On this instance dominance pruning removed too few labels to pay for its own cost.
- Compared: qualified flag, total cost and predicted time (cost and time to a relative 1e-09); the two engines agreed on them.
- Their schedules were identical.

**physio_batch_vs_reference**

- Engine A: reference ε-mode, ε scale 1 (physio model, 14 days, K = 41, workouts by sport: rest 1, bike 15, run 13, swim 9, brick 3).
- Engine B: batch ε-mode, ε scale 1 (physio model, 14 days, K = 41, workouts by sport: rest 1, bike 15, run 13, swim 9, brick 3).
- On this instance, engine A took 22.8 s and engine B took 1.28 s (A/B = 17.8).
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
| 0.25 | 9.4 s | 6.4 s to 9.4 s | 1.00 to 1.67 (n = 3) | 1.00 to 1.10 (n = 3) | 0 of 3 | 1.00 to 1.00 (n = 3) | 0 |
| 0.5 | 33.0 s | 13.6 s to 33.0 s | 1.00 to 1.81 (n = 3) | 1.03 to 1.81 (n = 2) | 1 of 3 | 1.00 to 1.00 (n = 3) | 0 |
| 1 | 38.6 s | 33.0 s to 38.6 s | 1.00 to 3.17 (n = 3) | ε never qualified | 3 of 3 | 1.00 to 1.00 (n = 3) | 0 |
| 2 | 46.4 s | 33.0 s to 46.4 s | 1.00 to 3.57 (n = 3) | ε never qualified | 3 of 3 | 1.00 to 1.00 (n = 3) | 0 |

The goal is used only in the final selection, so ε-mode misses a just-inside goal exactly when its time lost on the out-of-reach goal (same athlete, same scale) exceeds the 20-second margin. The just_inside count is not an independent result.

**All rows.**

| athlete | goal | ε scale | goal time | t* | brute force: qualified, time, sessions | ε: qualified, time, sessions | ε time − brute-force time (s) | cost ratio (ε / brute force) | brute force run time | ε run time | note |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trained | far | 0.25 | 18969.2 s | 19569.2 s | no, 19569.2 s, 2 sessions | no, 19577.8 s, 3 sessions | 8.7 s | — | 9.19 s | 0.0618 s |  |
| trained | far | 0.5 | 18969.2 s | 19569.2 s | no, 19569.2 s, 2 sessions | no, 19582.8 s, 1 sessions | 13.6 s | — | 9.19 s | 0.0188 s |  |
| trained | far | 1 | 18969.2 s | 19569.2 s | no, 19569.2 s, 2 sessions | no, 19604.2 s, 1 sessions | 35.0 s | — | 9.19 s | 0.0149 s |  |
| trained | far | 2 | 18969.2 s | 19569.2 s | no, 19569.2 s, 2 sessions | no, 19604.2 s, 1 sessions | 35.0 s | — | 9.19 s | 0.0115 s |  |
| trained | just_inside | 0.25 | 19589.2 s | 19569.2 s | yes, 19588.5 s, 1 sessions | yes, 19588.5 s, 1 sessions | 0.0 s | 1.00 | 12.0 s | 0.0722 s |  |
| trained | just_inside | 0.5 | 19589.2 s | 19569.2 s | yes, 19588.5 s, 1 sessions | yes, 19582.8 s, 1 sessions | -5.7 s | 1.03 | 12.0 s | 0.0144 s |  |
| trained | just_inside | 1 | 19589.2 s | 19569.2 s | yes, 19588.5 s, 1 sessions | no, 19604.2 s, 1 sessions | 15.7 s | — | 12.0 s | 0.00742 s |  |
| trained | just_inside | 2 | 19589.2 s | 19569.2 s | yes, 19588.5 s, 1 sessions | no, 19604.2 s, 1 sessions | 15.7 s | — | 12.0 s | 0.00660 s |  |
| trained | eps_reachable | 0.25 | 19582.8 s | 19569.2 s | yes, 19582.8 s, 1 sessions | yes, 19580.1 s, 2 sessions | -2.7 s | 1.38 | 15.5 s | 0.0618 s |  |
| trained | eps_reachable | 0.5 | 19587.8 s | 19569.2 s | yes, 19582.8 s, 1 sessions | yes, 19582.8 s, 1 sessions | 0.0 s | 1.00 | 11.5 s | 0.0168 s |  |
| trained | eps_reachable | 1 | 19609.2 s | 19569.2 s | yes, 19604.2 s, 1 sessions | yes, 19604.2 s, 1 sessions | 0.0 s | 1.00 | 9.96 s | 0.00827 s |  |
| trained | eps_reachable | 2 | 19609.2 s | 19569.2 s | yes, 19604.2 s, 1 sessions | yes, 19604.2 s, 1 sessions | 0.0 s | 1.00 | 8.85 s | 0.00640 s |  |
| trained | easy | 0.25 | 20169.2 s | 19569.2 s | yes, 19604.2 s, 1 sessions | yes, 19604.2 s, 1 sessions | 0.0 s | 1.00 | 9.09 s | 0.0564 s |  |
| trained | easy | 0.5 | 20169.2 s | 19569.2 s | yes, 19604.2 s, 1 sessions | yes, 19604.2 s, 1 sessions | 0.0 s | 1.00 | 9.09 s | 0.0145 s |  |
| trained | easy | 1 | 20169.2 s | 19569.2 s | yes, 19604.2 s, 1 sessions | yes, 19604.2 s, 1 sessions | 0.0 s | 1.00 | 9.09 s | 0.00725 s |  |
| trained | easy | 2 | 20169.2 s | 19569.2 s | yes, 19604.2 s, 1 sessions | yes, 19604.2 s, 1 sessions | 0.0 s | 1.00 | 9.09 s | 0.00625 s |  |
| untrained | far | 0.25 | 18400.2 s | 19000.2 s | no, 19000.2 s, 5 sessions | no, 19006.5 s, 6 sessions | 6.4 s | — | 9.09 s | 0.122 s |  |
| untrained | far | 0.5 | 18400.2 s | 19000.2 s | no, 19000.2 s, 5 sessions | no, 19016.9 s, 6 sessions | 16.8 s | — | 9.09 s | 0.0314 s |  |
| untrained | far | 1 | 18400.2 s | 19000.2 s | no, 19000.2 s, 5 sessions | no, 19038.7 s, 7 sessions | 38.6 s | — | 9.09 s | 0.0101 s |  |
| untrained | far | 2 | 18400.2 s | 19000.2 s | no, 19000.2 s, 5 sessions | no, 19046.6 s, 7 sessions | 46.4 s | — | 9.09 s | 0.00720 s |  |
| untrained | just_inside | 0.25 | 19020.2 s | 19000.2 s | yes, 19019.8 s, 4 sessions | yes, 19015.7 s, 4 sessions | -4.1 s | 1.10 | 9.55 s | 0.134 s |  |
| untrained | just_inside | 0.5 | 19020.2 s | 19000.2 s | yes, 19019.8 s, 4 sessions | yes, 19016.9 s, 6 sessions | -2.8 s | 1.81 | 9.55 s | 0.0367 s |  |
| untrained | just_inside | 1 | 19020.2 s | 19000.2 s | yes, 19019.8 s, 4 sessions | no, 19038.7 s, 7 sessions | 19.0 s | — | 9.55 s | 0.0130 s |  |
| untrained | just_inside | 2 | 19020.2 s | 19000.2 s | yes, 19019.8 s, 4 sessions | no, 19046.6 s, 7 sessions | 26.8 s | — | 9.55 s | 0.0176 s |  |
| untrained | eps_reachable | 0.25 | 19011.5 s | 19000.2 s | yes, 19009.4 s, 4 sessions | yes, 19008.6 s, 6 sessions | -0.8 s | 1.67 | 9.59 s | 0.130 s |  |
| untrained | eps_reachable | 0.5 | 19021.9 s | 19000.2 s | yes, 19019.8 s, 4 sessions | yes, 19016.9 s, 6 sessions | -2.8 s | 1.81 | 9.19 s | 0.0368 s |  |
| untrained | eps_reachable | 1 | 19043.7 s | 19000.2 s | yes, 19043.3 s, 3 sessions | yes, 19038.7 s, 7 sessions | -4.5 s | 3.17 | 8.89 s | 0.00991 s |  |
| untrained | eps_reachable | 2 | 19051.6 s | 19000.2 s | yes, 19049.0 s, 3 sessions | yes, 19046.6 s, 7 sessions | -2.4 s | 3.57 | 9.18 s | 0.00696 s |  |
| untrained | easy | 0.25 | 19600.2 s | 19000.2 s | yes, 19147.2 s, 1 sessions | yes, 19147.2 s, 1 sessions | 0.0 s | 1.00 | 8.86 s | 0.110 s |  |
| untrained | easy | 0.5 | 19600.2 s | 19000.2 s | yes, 19147.2 s, 1 sessions | yes, 19147.2 s, 1 sessions | 0.0 s | 1.00 | 8.86 s | 0.0328 s |  |
| untrained | easy | 1 | 19600.2 s | 19000.2 s | yes, 19147.2 s, 1 sessions | yes, 19147.2 s, 1 sessions | 0.0 s | 1.00 | 8.86 s | 0.0116 s |  |
| untrained | easy | 2 | 19600.2 s | 19000.2 s | yes, 19147.2 s, 1 sessions | yes, 19147.2 s, 1 sessions | 0.0 s | 1.00 | 8.86 s | 0.00726 s |  |
| heavy | far | 0.25 | 19222.4 s | 19822.4 s | no, 19822.4 s, 1 sessions | no, 19831.8 s, 1 sessions | 9.4 s | — | 8.70 s | 0.0510 s |  |
| heavy | far | 0.5 | 19222.4 s | 19822.4 s | no, 19822.4 s, 1 sessions | no, 19855.4 s, 1 sessions | 33.0 s | — | 8.70 s | 0.0166 s |  |
| heavy | far | 1 | 19222.4 s | 19822.4 s | no, 19822.4 s, 1 sessions | no, 19855.4 s, 1 sessions | 33.0 s | — | 8.70 s | 0.00762 s |  |
| heavy | far | 2 | 19222.4 s | 19822.4 s | no, 19822.4 s, 1 sessions | no, 19855.4 s, 1 sessions | 33.0 s | — | 8.70 s | 0.0136 s |  |
| heavy | just_inside | 0.25 | 19842.4 s | 19822.4 s | yes, 19839.6 s, 1 sessions | yes, 19833.8 s, 1 sessions | -5.8 s | 1.02 | 9.75 s | 0.0456 s |  |
| heavy | just_inside | 0.5 | 19842.4 s | 19822.4 s | yes, 19839.6 s, 1 sessions | no, 19855.4 s, 1 sessions | 15.8 s | — | 9.75 s | 0.0132 s |  |
| heavy | just_inside | 1 | 19842.4 s | 19822.4 s | yes, 19839.6 s, 1 sessions | no, 19855.4 s, 1 sessions | 15.8 s | — | 9.75 s | 0.0102 s |  |
| heavy | just_inside | 2 | 19842.4 s | 19822.4 s | yes, 19839.6 s, 1 sessions | no, 19855.4 s, 1 sessions | 15.8 s | — | 9.75 s | 0.00654 s |  |
| heavy | eps_reachable | 0.25 | 19836.8 s | 19822.4 s | yes, 19833.8 s, 1 sessions | yes, 19833.8 s, 1 sessions | 0.0 s | 1.00 | 9.46 s | 0.0414 s |  |
| heavy | eps_reachable | 0.5 | 19860.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 8.94 s | 0.0162 s |  |
| heavy | eps_reachable | 1 | 19860.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 8.69 s | 0.00839 s |  |
| heavy | eps_reachable | 2 | 19860.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 13.2 s | 0.0330 s |  |
| heavy | easy | 0.25 | 20422.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 11.8 s | 0.0492 s |  |
| heavy | easy | 0.5 | 20422.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 11.8 s | 0.0207 s |  |
| heavy | easy | 1 | 20422.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 11.8 s | 0.0137 s |  |
| heavy | easy | 2 | 20422.4 s | 19822.4 s | yes, 19855.4 s, 1 sessions | yes, 19855.4 s, 1 sessions | 0.0 s | 1.00 | 11.8 s | 0.0125 s |  |

The column "ε time − brute-force time (s)" compares the two engines' schedules for the same goal. On a `far` row brute force's time is the best achievable time, so the value is the time ε-mode lost. On the other rows brute force returns the cheapest schedule that meets the goal, not the fastest; a negative value there means ε-mode's schedule was faster than that one, at a higher cost wherever the cost ratio is above 1, and is not a gain.

### ε-mode vs exact mode on ToyModel instances

The ToyModel is a search test model, so this part shows how ε-merging behaves in the search and says nothing about PhysioModelV1 plans. Exact mode is the truth in this part. Each row solves one toy instance in exact mode and in ε-mode, in one fresh process.

ε scales used and the box sizes they stand for: scale 0.5 = boxes: fitness 1, fatigue 1; scale 1 = boxes: fitness 2, fatigue 2; scale 2 = boxes: fitness 4, fatigue 4 (fitness and fatigue in the ToyModel's own units).

| days | workouts (K) | ε scale (box sizes) | exact: qualified, cost, time | ε: qualified, cost, time | cost ratio (ε / exact) | ε time − exact time (s) | exact run time | ε run time | exact max labels | ε max labels | same schedule | truth violated | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 14 | 6 | 0.5 (boxes: fitness 1, fatigue 1) | yes, 22, 19640.0 s | yes, 22, 19640.0 s | 1.00 | 0.0 s | 0.0347 s | 0.190 s | 352 | 2,241 | no | no |  |
| 14 | 6 | 1 (boxes: fitness 2, fatigue 2) | yes, 22, 19640.0 s | yes, 23, 19630.0 s | 1.05 | -10.0 s | 0.0444 s | 0.0414 s | 352 | 669 | no | no |  |
| 14 | 6 | 2 (boxes: fitness 4, fatigue 4) | yes, 22, 19640.0 s | yes, 25, 19570.0 s | 1.14 | -70.0 s | 0.0348 s | 0.0149 s | 352 | 208 | no | no |  |
| 28 | 6 | 0.5 (boxes: fitness 1, fatigue 1) | yes, 28, 19640.0 s | yes, 28, 19640.0 s | 1.00 | 0.0 s | 0.182 s | 0.765 s | 648 | 3,712 | yes | no |  |
| 28 | 6 | 1 (boxes: fitness 2, fatigue 2) | yes, 28, 19640.0 s | yes, 31, 19630.0 s | 1.11 | -10.0 s | 0.217 s | 0.213 s | 648 | 1,099 | no | no |  |
| 28 | 6 | 2 (boxes: fitness 4, fatigue 4) | yes, 28, 19640.0 s | yes, 34, 19610.0 s | 1.21 | -30.0 s | 0.191 s | 0.0496 s | 648 | 317 | no | no |  |
| 56 | 6 | 0.5 (boxes: fitness 1, fatigue 1) | yes, 36, 19640.0 s | yes, 36, 19640.0 s | 1.00 | 0.0 s | 0.709 s | 2.27 s | 760 | 4,212 | yes | no |  |
| 56 | 6 | 1 (boxes: fitness 2, fatigue 2) | yes, 36, 19640.0 s | yes, 39, 19630.0 s | 1.08 | -10.0 s | 0.695 s | 0.632 s | 760 | 1,290 | no | no |  |
| 56 | 6 | 2 (boxes: fitness 4, fatigue 4) | yes, 36, 19640.0 s | yes, 42, 19610.0 s | 1.17 | -30.0 s | 0.779 s | 0.166 s | 760 | 381 | no | no |  |

Cost ratio: ε-mode's total cost over exact mode's, when both qualified and exact mode's cost is not zero (otherwise "—"). A row is a truth violation when ε-mode qualified and exact mode did not, or both qualified and ε-mode's cost was lower. When exact mode qualified it returned the cheapest schedule that meets the goal, not the fastest, so a negative "ε time − exact time" on such a row means ε-mode's schedule was faster than that one and is not a gain.

## 5. Plan diagnostics for the reference athlete

Profile profile_703.json: 111 days in 16 calendar weeks. ε scale used: 1; retries: 0. One plan, one run: 198 s, peak memory 1643 MB (whole measuring process). The run time is the whole of make_plan: preparing the inputs, the search, any retries and the replay check.
Spec latency target (a 16-week block in about one minute, 60 s): this plan's block is 16 calendar weeks (111 days); make_plan took 198 s, target not met.
Predicted finish 19351.3 s; goal 18000.0 s; baseline (the race time estimated from the profile's benchmarks: each sport's predicted split plus the median transition times) 19156.5 s; goal not met.

| week starting | hours | ceiling hours | sessions |
|---|---|---|---|
| 2027-01-04 | 0.8 | 10.0 | 1 |
| 2027-01-11 | 5.8 | 10.0 | 5 |
| 2027-01-18 | 9.8 | 10.0 | 5 |
| 2027-01-25 | 9.8 | 10.0 | 5 |
| 2027-02-01 | 9.0 | 10.0 | 5 |
| 2027-02-08 | 8.8 | 10.0 | 5 |
| 2027-02-15 | 9.8 | 10.0 | 7 |
| 2027-02-22 | 9.8 | 10.0 | 6 |
| 2027-03-01 | 9.8 | 10.0 | 6 |
| 2027-03-08 | 10.0 | 10.0 | 5 |
| 2027-03-15 | 10.0 | 10.0 | 7 |
| 2027-03-22 | 10.0 | 10.0 | 4 |
| 2027-03-29 | 9.2 | 10.0 | 6 |
| 2027-04-05 | 9.8 | 10.0 | 6 |
| 2027-04-12 | 9.8 | 10.0 | 6 |
| 2027-04-19 | 0.0 | 10.0 | 0 |

Share of training minutes by sport: swim 15.0%, bike 68.5%, run 16.5%.

Taper: final week 0.0 h against a peak week of 10.0 h (fraction 0). The reporting threshold is 0.6: a plan is reported as tapering when the final week's hours are below that fraction of the peak week's. Taper present by that rule.
The final week is partial: it has 6 days, not 7.
Longest run of rest days: 6; longest run of days without rest: 12.

## What these numbers do not show

- Every model parameter is an unfitted placeholder (see model_provenance), so section 5 describes the machinery, not good training.
- Run times are single runs on one machine; they are not averaged and vary between runs.
- Section 4's first part uses brute force as the truth, so it covers only a block of 8 training days with 5 workouts. It says nothing measured about the ε gap on full-length PhysioModelV1 blocks.
- The spec's latency target (a 16-week block in about a minute) is compared in section 5 against one measured make_plan run; nothing here is extrapolated.
- Section 4's first part measures 3 athletes that differ only in recent training volume, on one 8-day block with 5 workouts. It supports no rate, no claim about 16-week blocks, and no claim that a finer scale is always better.
- In section 4, on the out-of-reach (`far`) goals, ε-mode scheduled more sessions than the optimum for the untrained athlete (at ε scales 0.25, 0.5, 1, 2) and fewer for the trained one (at ε scales 0.5, 1, 2); "under-trains" is not a general description.
- Peak memory is the whole measuring process, not the search alone.
