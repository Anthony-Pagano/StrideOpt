# StrideOpt

[![CI](https://github.com/Anthony-Pagano/StrideOpt/actions/workflows/ci.yml/badge.svg)](https://github.com/Anthony-Pagano/StrideOpt/actions/workflows/ci.yml)

An endurance training schedule optimiser: from a goal race, a goal time and a few benchmarks, one search over every day of the block returns a dated plan of workouts with absolute targets.

**Live demo: [stride-opt.vercel.app](https://stride-opt.vercel.app)** — the web app, running the real optimiser on
your own answers. Most plans take a few seconds; the longest the live site's caps allow (a 24-week 70.3 block at
20 hours a week) took up to about 70 s on a laptop and may take longer on Vercel's single vCPU
([`api/README.md`](api/README.md), "eps_scale and speed"). A plan is kept only in your browser.

![The web app's plan view in demo mode: a 70.3 triathlon plan headed "On track: predicted 5:30 vs goal 5:30", with the demo note, the sample athlete, the race, the synthetic field, the predicted swim, bike and run splits, and the calendar's weeks 5 to 9 (weeks 1 to 4 not shown) of run, bike, brick and swim workouts, each with its duration, ending with a lighter week 9](docs/images/plan-calendar.png)

*The plan view in the web app's local demo mode (its mock API, not the live site): the optimiser's own 70.3 plan for
a sample athlete, computed in advance, with weeks 5–9 of its 10-week calendar. Weeks 1–4, not shown, hold the weekly
minimum of 5.5 hours and are almost all cycling (one run in week 2); week 9 is the taper's step-down week.*

## Highlights

- **Exact search checked against brute force.** On the search's simple test model (7 days, 9 workouts), exact
  dynamic programming matched brute force on qualification, total cost and predicted time (by a different
  schedule, tied on all three) in 0.00791 s against 6.82 s: about 860 times faster
  ([`benchmarks/report.md`](benchmarks/report.md), section 3).
- **15.2 times faster, same answer.** At ε scale 1, the NumPy batch ε-search ran 15.2 times faster than the plain
  reference implementation on a 14-day block with all 41 catalogue entries, with identical schedules (same
  section).
- **Close to the optimum.** On an 8-day block for three athletes the API's plans are within 12.3 s of brute
  force's best time ([`benchmarks/report.md`](benchmarks/report.md), section 4), and on a 14-day block within
  54.9 s (0.28 %), found in 0.042 s against brute force's 4 h 35 min (see "How it works").
- **A 16-week plan in seconds.** At the API's default ε scale of 2, the API's contract example (a 16-week 70.3
  block, goal 7:00, reached by the first search) took 7.2 s; the same block with an out-of-reach 5:00 goal, which
  runs both searches, 14.9 s; and an under-trained athlete's 15-week block 23.0 s (single runs on one laptop,
  2026-12-06, [`api/README.md`](api/README.md)). The coarser boxes cost accuracy, as "Status and limits" explains.
- **1,322 Python tests and 362 web tests** at the time of writing, plus Playwright end-to-end tests with
  accessibility checks; CI runs them all on every push to `main` and every pull request.

## Overview

StrideOpt plans an entire endurance training block in one go. You give it a goal race and time, the dates of the
block, a weekly hours ceiling and a few fitness benchmarks; it returns one dated plan in which every day is either
rest or a single workout with its structure, duration and absolute targets (power, pace or swim speed). The model
covers swimming, cycling and running; the races offered today are a 70.3 triathlon, the first use case, and three
running distances (10 km, half marathon, marathon). Behind it are a
physiological model of fitness and fatigue and a dynamic-programming search over every day of the block, with an
exact mode checked against brute force and benchmarks that report what was measured and nothing more.

## How it works

**Inputs.** The goal race and goal time, the block's start date and race date, a weekly hours ceiling, gender and
age group, benchmarks per sport (bike FTP or 20-minute power, a 5 km or 10 km run time, 400 m and 200 m swim
times) and recent weekly training hours. The race is compared with a field of finishers of the same distance,
gender and age group, so a goal time has a meaning: the web app offers one race per distance (10 km, half
marathon, marathon, 70.3) and says whether its field is synthetic or real.

**The model.** Each sport has a fitness that decays exponentially from day to day and grows with training, with
diminishing returns and partial transfer between sports (cycling and running help each other a little; the model
gives swimming no carry-over to the other sports). Three fatigue components (overall, legs, upper body) build up
with load and decay overnight; a workout the current state cannot complete is infeasible that day. On race day
each sport's fitness, less a fatigue penalty, is turned into a split through the quantiles of the field, and the
predicted finish is the sum of splits and transitions. Every parameter lives in
[`engine/optimiser/config/physio_v1.yaml`](engine/optimiser/config/physio_v1.yaml) with a status and a source, and
each plan lists them.

**The search.** A layered dynamic programme over the days of the block: each partial schedule is a label (model
state, fatigue cost so far, hours used this week), extended each day by one of the 41 catalogue entries (rest is
one of them), within the weekly ceiling and the training-load rules (see "Status and limits"). If any schedule
reaches the goal time, the plan is the one with the least accumulated fatigue; otherwise it is the fastest.

Exact mode drops a label only when another label is at least as cheap and dominates it, meaning it is at least as
fit and no more fatigued in every component. By the spec's argument this loses nothing if the model is monotone (a
dominating state never does worse: property P3), which property tests check on sampled states. Plans use ε-mode,
which divides the state space into boxes and keeps one label per box. At ε scale 1, the spec's sizes, a bike or
run box is about 2 minutes of predicted split; a larger scale multiplies every box width. This caps the number of
labels per day, so by design the work grows linearly with the number of days (spec §8).

Which label a box keeps matters. Keeping the cheapest one lets a partial plan that rested beat one that trained,
so a plan can under-train. So a plan runs up to two searches: the first keeps the cheapest label per box, and if
its plan misses the goal, a second keeps the fittest (the lowest predicted finish if the race were the next
morning), and the better of the two plans is returned (spec §7.3, decisions FB-1 to FB-5). On the live site the
second search stops at the request's deadline, and the first plan is returned.

**The output.** A dated plan with the predicted finish and splits, weekly hours against the ceiling, and the model's
assumptions. The web app shows it as a calendar with workout detail and CSV and ICS exports.

Measured, from [`benchmarks/report.md`](benchmarks/report.md) (single runs on one laptop; the speed-ups are in the
Highlights above): ε-mode search time at scale 1 (one search, cheapest label per box) grew from 20.7 s for 56 days
to 186 s for 168 days, about 9.0 times the time for 3 times the days (linear fit R² = 0.994, intercept −68.5 s):
over the measured range it grew faster than in proportion to block length.

Brute force against the live search, with the training-load rules on (measured outside the generated report, on
the same laptop and inputs): on the example 70.3 athlete's last 14 days before the race with the ε-gap benchmark's
5 workouts (5^14 ≈ 6.1 × 10⁹ schedules), exhaustive brute force took 16,523 s (4 h 35 min, 2.71 µs per nominal
schedule; one run, 2026-12-05). No plan reaches the goal on that block, so brute force's plan is the fastest
possible (19,861.6 s predicted), and the API's ε search at scale 2 runs both of its searches. It took 0.042 s
(median of three runs; 0.066 s for the first call in a fresh process; 2026-12-06, brute force not rerun, since the
model and the block are unchanged), about 395,000 times faster (250,000 times for the first call), and its plan
predicts 19,916.5 s, 54.9 s (0.28 %) slower than the optimum. The first search alone, the live search before
2026-12-06, took 0.022 s and was 122.8 s (0.62 %) slower. At the same cost per schedule, brute force on the
111-day 16-week example would take about 3 × 10⁶⁴ years with those 5 workouts, and about 10¹⁶⁶ years with all 41
catalogue entries (the cost per nominal schedule fell from 3.1 µs at 9 days to 2.7 µs at 14, so this is an order of
magnitude, not a forecast).

## Run it

Prerequisites: Python 3.12 with [uv](https://docs.astral.sh/uv/), and Node 22. `uv sync` and `npm ci` download
dependencies, so they need network access; `uv sync` creates a `.venv` in the repository.

From the repository root, build the events database (the synthetic field; `data/` is git-ignored) and start the
API on port 8000:

```sh
uv sync
mkdir -p data
uv run optimiser events build-fixture --db data/events.sqlite3
uv run uvicorn api.main:app --port 8000
```

A database built before generic races existed should be rebuilt with
`uv run optimiser events build-fixture --db data/events.sqlite3`; this keeps existing plans working.

In a second terminal, start the web app on <http://localhost:5173> against that API:

```sh
cd web
npm ci
npm run dev:real
```

The web app reads the API address from `VITE_API_BASE_URL` (default `http://localhost:8000`), and the API accepts
requests from `http://localhost:5173` by default (`STRIDEOPT_CORS_ORIGINS`). The API plans at ε scale 2
(`STRIDEOPT_EPS_SCALE`), twice the spec's box widths (timings in the Highlights above and in
[`api/README.md`](api/README.md)); see "Status and limits" for what that costs.

To try the interface without Python, run the web app against its built-in mock API, which serves the optimiser's
plans for sample athletes, computed in advance (see [`web/README.md`](web/README.md)):

```sh
cd web
npm ci
npm run dev
```

## Deploy

The live site is two Vercel projects from this repository, the API in serverless mode and the web app built in live
mode: [`docs/deploying.md`](docs/deploying.md) gives the steps. `scripts/check_live_stack.sh` runs the same stack
locally, end to end, in a real browser.

## Use the command line

Check a profile: the field it is compared with, the anchors derived from its benchmarks, and the starting
estimate per sport:

```sh
uv run optimiser profile check --profile cli/examples/profile_703.json --db data/events.sqlite3
```

Plan a 3-week 70.3 block at the spec's box sizes and write it as CSV (`--out plan.json` gives the full result,
including every model parameter and its status):

```sh
uv run optimiser plan --profile cli/examples/profile_703_3weeks.json --db data/events.sqlite3 --out plan.csv
```

`--eps-scale F` makes the boxes coarser (faster, less accurate) and `--mode exact` runs exact mode, which is only
practical on very small blocks.

## Project layout

| Folder | What it holds |
|---|---|
| [`engine/`](engine/optimiser) | The planning library: athlete models, the search, the events database, the workout catalogue, configuration. |
| [`api/`](api) | FastAPI service that runs plan generation as background jobs, or inside each request on Vercel. |
| [`web/`](web) | React and TypeScript web app: questionnaire, progress, plan calendar, exports. |
| [`cli/`](cli) | The `optimiser` command and example profiles. |
| [`scripts/`](scripts) | The web demo's precomputed plans, the run-cache measurement, the live stack's end-to-end check. |
| [`benchmarks/`](benchmarks) | The benchmark harness and its generated report. |
| [`tests/`](tests) | Unit, property, integration and API tests. |
| [`docs/`](docs) | The specification, the decision log, the deployment guide, and the real-data design and quality reports. |

## Tests and benchmarks

```sh
uv run pytest -q
cd web && npm test
```

The web app also has Playwright end-to-end tests; see [`web/README.md`](web/README.md). The
[CI workflow](.github/workflows/ci.yml) runs all of them, with the type check and lint.

[`benchmarks/report.md`](benchmarks/report.md) is generated, never hand-edited. It measures run time and memory
against block length and catalogue size, the speed-up comparisons, ε-mode's gap to the true optimum on blocks small
enough for brute force, and a diagnostic of one 16-week plan, and ends with what its numbers do not show. To check
the generator quickly at small sizes without overwriting the report:

```sh
uv run python -m benchmarks.report --quick --out report-quick.md
```

Without `--quick` and `--out`, the same command measures at full size and rewrites `benchmarks/report.md`.

## Status and limits

- **Every model parameter is an unfitted placeholder.** They are marked `status: assumption` in the config (only
  the ε box settings are decisions), so a plan shows how the machinery behaves, not good training.
- **The default field of finishers is synthetic**, and the interface says so. Real results for the 70.3 and the
  marathon, from openly licensed research datasets (CC BY 4.0), can be ingested;
  [`docs/data/`](docs/data) has the design and the data quality report.
- **ε-mode is approximate.** Boxes merge partial plans, so the search can miss the best plan. The second search
  (keep the fittest label per box) removes most of the under-training the cheapest rule caused (decision M3-16):
  against brute force on one 8-day block for three athletes, the API's plans lose at most 12.3 s of predicted time
  on out-of-reach goals (4.5 s at the spec's box sizes), where the cheapest rule alone lost up to 112.8 s (48.6 s),
  and they meet every goal set 20 s above the best possible time ([`benchmarks/report.md`](benchmarks/report.md),
  section 4). A plan reaching the goal can carry more fatigue than the least-fatigue plan that does (up to 1.15
  times there). When the first search already reaches the goal, its plan is kept; on the spike's 8-day set, running
  the fittest search too would have found a plan with less fatigue in 5 of 82 such cases (0.2–19.9 % less; decision
  FB-3).
- **Training-load rules shape every plan, and their numbers are placeholders too** (spec §7.2.1, decisions TL-1 to
  TL-18). Outside the taper, each full week trains at least 67 % of the athlete's recent weekly hours in the race's
  sports (athletes under 2 recent hours a week have no minimum there). The taper (two calendar weeks before a 70.3
  or marathon, one before shorter races) caps each week against the athlete's modelled chronic load, with room for
  at least one session. No session in the final 10 days is longer than a per-sport cap, and an acute:chronic ratio
  above 1.5 is infeasible. There are no per-sport rules yet, so sports can be spread unevenly: the 16-week example
  plan at scale 2 has a week of six runs followed by a week with none. Per-sport rules are the next step (phase 2).
- **Speed has a cost.** A plan whose first search misses the goal runs two, so it takes about 2–3 times as long: the
  slowest the live site allows took about 70 s ([`api/README.md`](api/README.md)). At the spec's box sizes the
  16-week example took 261 s, against the spec's target of about one minute and 85.3 s with one search
  ([`benchmarks/report.md`](benchmarks/report.md), section 5); at scale 2, the API's default, it took 14.9 s.
- **Exact mode is only practical on very small blocks.** With continuous states, dominance prunes little: on a
  6-day block with 5 workouts and the physiological model, exact mode was slower than brute force.
- Version 1 does not cover wearables, activity tracking, re-planning after missed sessions or per-workout
  explanations.

## Further reading

- [`docs/spec.md`](docs/spec.md): the specification, including the model (section 6), the search (section 7) and
  the complexity claims (section 8).
- [`docs/decisions.md`](docs/decisions.md): every design decision and known limitation, with its reason.
- [`benchmarks/report.md`](benchmarks/report.md): the measured run times, speed-ups and ε-mode gap.
- [`api/README.md`](api/README.md): the API's endpoints, settings and job handling.
- [`web/README.md`](web/README.md): the web app's scripts, mock API and tests.
- [`docs/deploying.md`](docs/deploying.md): deploying the API and the web app on Vercel.

## Licence

MIT — see [LICENSE](LICENSE).
