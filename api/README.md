# StrideOpt API (M5)

A FastAPI service in front of the planning engine. It validates a profile, runs plan generation as a
background job, stores the job state in SQLite, and serves the result as JSON, CSV or ICS. All planning logic
stays in `engine/`; `api/` only validates, schedules jobs and maps the engine result to the HTTP contract.

## Two modes

`STRIDEOPT_MODE` picks one:

- **`server`** (default): one long-running process. Plans run as jobs in a process pool; the browser polls
  `GET /api/plans/{id}` and downloads exports by job id. Everything below about jobs applies to this mode.
- **`serverless`**: for hosts such as Vercel's Python functions, where a response ends the request's work and
  instances keep no shared disk. No process pool and no job store are started, and nothing needs the ASGI
  lifespan. `POST /api/plans/run` plans inside the request and returns the plan; the browser keeps it and posts
  it back to `POST /api/exports/plan.csv` or `.ics`. The job endpoints answer 404
  `{"detail": "this deployment plans synchronously: use POST /api/plans/run"}`. If `STRIDEOPT_EVENTS_DB` does
  not exist, the synthetic fixture is built there on first use (about 0.4 s on the development laptop, up to
  about 1 s with nothing cached; once per instance; concurrent first requests wait for one build).

`POST /api/plans/run` and the two `POST /api/exports/...` endpoints work in both modes.

**Engine changes: none.** The M5 brief (section 5.4) asked for a progress hook if the engine had none. It
already has one: `make_plan(..., progress=)` passes it to `solve`, which calls `progress(d + 1, D)` after every
planned day. The API uses that.

## Run it

```bash
uv sync
mkdir -p data
uv run optimiser events build-fixture --db data/events.sqlite3    # synthetic events DB (data/ is gitignored)
uv run uvicorn api.main:app --port 8000
```

Run **one server process: no `--workers`**. On startup every `queued` or `running` job is marked `failed`
("server restarted"), so a second process sharing the job store would fail the first one's live jobs. This is
documented, not enforced.

Keep `STRIDEOPT_JOBS_DB` on the Linux filesystem, not on a WSL `/mnt/c` (DrvFs) path. SQLite WAL needs shared
memory, which DrvFs does not support reliably.

If the events DB is missing the app refuses to start and names the `build-fixture` command (server mode).

Serverless mode locally, as Vercel runs it (the events DB is built in the temporary directory on first use):

```bash
uv run uvicorn api.vercel_app:app --port 8000
```

A database built before generic races existed should be rebuilt with
`uv run optimiser events build-fixture --db data/events.sqlite3`; this keeps existing plans working. Until it is,
the app logs a warning at startup naming that command.

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `STRIDEOPT_EVENTS_DB` | `data/events.sqlite3` | Events database, opened read-only. |
| `STRIDEOPT_JOBS_DB` | `data/jobs.sqlite3` | Job store; parent directory is created if missing. |
| `STRIDEOPT_MAX_WORKERS` | `2` | Worker processes in the pool. |
| `STRIDEOPT_JOB_TIMEOUT_S` | `600` | Per-job limit, counted from when the worker starts the job. |
| `STRIDEOPT_EPS_SCALE` | `2` | Box-size multiplier passed to `make_plan` (eps mode). |
| `STRIDEOPT_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins; a trailing `/` is removed from each (a browser's `Origin` has none). |
| `STRIDEOPT_MODE` | `server` | `server` or `serverless` (see "Two modes"). |
| `STRIDEOPT_RUN_TIMEOUT_S` | `240` | Limit for one `POST /api/plans/run` plan, counted from when planning starts (below Vercel's 300 s). |
| `STRIDEOPT_RUN_QUEUE_S` | `30` | How long a `POST /api/plans/run` waits for the planner while another plan runs in the same process. |
| `STRIDEOPT_MAX_BLOCK_WEEKS` | `24` in serverless mode, none in server mode | Longest block `POST /api/plans/run` accepts, in whole weeks. |
| `STRIDEOPT_MAX_WEEKLY_HOURS` | `20` in serverless mode, none in server mode | Highest `weekly_hours_ceiling` `POST /api/plans/run` accepts. |
| `STRIDEOPT_RUN_CACHE_SIZE` | `64` | Outcomes (plans and no-feasible-schedule refusals) `POST /api/plans/run` keeps in memory, and as many for `POST /api/plans` jobs (0: no cache); least recently used evicted. |

In serverless mode the default `STRIDEOPT_EVENTS_DB` is `strideopt-events.sqlite3` in the system temporary
directory (`/tmp` on Vercel), and `STRIDEOPT_JOBS_DB`, `STRIDEOPT_MAX_WORKERS` and `STRIDEOPT_JOB_TIMEOUT_S` are
unused.

The two caps bound how long one plan can take on a public deployment: a valid 52-week block at 40 h took about
103 s and 374 MB locally (on Vercel's single vCPU it could reach the run timeout), while the worst case measured at
the caps is given under "eps_scale and speed". A profile beyond a cap gets 422
`{"detail": "blocks longer than 24 weeks are not available on this deployment", "field": "block_weeks"}` or
`{"detail": "weekly hours above 20 are not available on this deployment", "field": "weekly_hours"}`, after the
usual profile checks; `field` names the input refused, and no other 422 carries it. `STRIDEOPT_MAX_BLOCK_WEEKS`
must be a whole number.

A non-numeric value or one that is 0 or less stops startup with a message naming the variable; so does a
`STRIDEOPT_MODE` other than `server` or `serverless`.

## Endpoints

| Method and path | Result |
|---|---|
| `GET /api/health` | `{"status": "ok"}` |
| `GET /api/events` | The generic races (one per distance), or every event if the database has none. `?all=true` lists every event, generic ones first (by total race distance); `?all=` takes only `true` or `false` (else 422). Fields: `id`, `name`, `event_type`, `location`, `sports`, `generic`, `field_source`, `field_synthetic`, `field_races`, `field_years`. |
| `GET /api/events/{id}/strata` | `{"genders": [...], "age_groups": [...]}`, only values the events DB can plan for. Unknown id: 404. |
| `POST /api/plans` | Validates the profile, creates a job, returns `202 {"job_id"}`. |
| `GET /api/plans/{id}` | Status, `progress` (0 to 1), `error`, `result` when done, and `goal_event_id` (the race the plan was requested for, at every status). The result's `field` is the field the plan was computed against (see "Generic races"). Unknown id: 404. |
| `GET /api/plans/{id}/export.csv` | `date,sport,workout_name,duration_min,targets`, one row per day, rest included. |
| `GET /api/plans/{id}/export.ics` | One all-day `VEVENT` per non-rest day. |
| `POST /api/plans/run` | Same body and 422s as `POST /api/plans`; plans inside the request (ε mode at `STRIDEOPT_EPS_SCALE`, with the same retries as a job) and returns `200 {"goal_event_id", "result"}`, `result` being what a finished job returns. Errors: 504 `"planning took longer than N s"`; 422 `"no feasible schedule: ..."` (a failed job's text); 503 `"the planner is busy; try again in a minute"` when another plan holds the planner for longer than `STRIDEOPT_RUN_QUEUE_S`. |
| `POST /api/exports/plan.csv` | Body: a plan `result`. The same CSV as `export.csv`, as `strideopt-plan.csv`. |
| `POST /api/exports/plan.ics` | Body: a plan `result`. The same ICS as `export.ics`, as `strideopt-plan.ics`, except the event uids (from a SHA-256 of the plan's canonical JSON, so the same plan gives the same uids) and `DTSTAMP` (the request time). |

**Run cache.** `POST /api/plans/run` keeps each successful plan in memory, and each refusal of a profile no
schedule satisfies (its 422 `"no feasible schedule: ..."`), so an identical request returns the stored response at
once, without waiting for the planner (the response header `X-StrideOpt-Cache` is `hit` or `miss`; the body is
the stored one, including the original run's `search_meta.runtime_s`). In server mode `POST /api/plans` does the
same for jobs: when an identical request's job ended `done` or with no feasible schedule, the new job is created
already finished with that result or error (its 202 carries `X-StrideOpt-Cache: hit`), and no worker runs. The key is a SHA-256 of
the canonical JSON of the validated profile (so spellings that validate alike share a key: key order, `18000` or
`18000.0`, an omitted or null benchmark), the ε scale, the content of the model configuration and the workout
catalogue, and a hash of the events database file. The cache is looked up after validation and the caps, so a
request a deployment refuses is still refused; no other error is cached (a timeout, a validation error, an
internal error, a race removed from the database); two concurrent first requests for the same plan may both plan.
Size: `STRIDEOPT_RUN_CACHE_SIZE`, for each of the two caches. Workers load the model configuration and the
catalogue once per process. On a serverless platform the cache lives in the memory of
one instance, so only repeats that reach a warm instance are served from it. `uv run python -m scripts.measure_run_cache`
measures first-request and repeat times against a fresh server; a hit still includes request validation, so the
repeat time is not the planner's speed-up alone.

Exports: unknown id 404; job not `done` (queued, running or failed) 409. Every error body is
`{"detail": "<string>"}`, including 422 (all problems joined in one string; a body that is not JSON gives
`"request body is not valid JSON"`; a cap's refusal adds `field`, see "Settings") and 500 (`"internal server error"`, with CORS headers, traceback logged once
in the server log).

`gender` is `male` or `female` (mapped to the engine's `M`/`F`). `POST` runs the engine's `prepare_inputs` once
before creating the job, so an unplannable stratum or benchmark gives a 422 now, not a failed job later.

One plan runs at a time per process: `POST /api/plans/run` takes a lock before planning (validation comes first,
so a bad profile is a 422 at once). The route is a sync FastAPI route, so waiting and planning happen in a worker
thread and the event loop keeps answering other requests. The timeout is enforced as a job's is: the engine's
progress callback (once per planned day) raises past the deadline, through the same function the worker uses
(`plan_with_deadline` in `api/worker.py`).

A plan keeps running, and holds its instance's lock, until it finishes or reaches the timeout even if the visitor
leaves; the caps bound how long that can be.

## Generic races

A generic race is one per distance whose id is the event type's name (`10k`, `half_marathon`, `ironman_70_3`,
`marathon`); it is compared against the pooled curve of every result of that distance in the events DB. Its id
works as `goal_event_id` like any other. By default `GET /api/events` lists only generic races; if the database
has none (one built before they existed) it lists every event, each with `generic: false`. Every event carries a
description of the field behind its type's pooled curve: `field_source` is the source text of the curves (several
are joined with `; `), `field_synthetic` is true when that source is the synthetic fixture, `field_races` counts
the specific races of the type that have results, and `field_years` lists the years the curves cover (for example
`"2025"` or `"2015,2016,2017"`). When the type has no pooled curve the event is still listed, with `field_source`
empty, `field_synthetic` false, `field_races` 0 and `field_years` empty: those values mean "no field", not
"real data". These `field_*` values describe the field as the database holds it now, which a later ingest can
change; a plan's result records the field the plan used in `field`: `source`, `synthetic`, `pooled` (true for the
type's pooled curve, false for the race's own), `races` (for a pooled curve, the type's specific races with
results; for a race's own curve, 1) and `years`. It is `null` for a plan stored before plans recorded it. A job
whose race has been removed from the database since it was queued fails with "unknown event 'ID'".

## Jobs

- A `ProcessPoolExecutor` (spawn, not fork) runs `run_job`. The worker writes its own status and progress to the
  jobs SQLite file (stdlib `sqlite3`, WAL, one short connection per operation).
- Timeout is cooperative: the progress callback (once per planned day) raises when past the deadline, and the
  job is marked failed. `GET /api/plans/{id}` also fails a `running` job older than timeout + 30 s.
- A dead worker process is replaced automatically: a broken pool is recreated on the next submit. When one
  worker dies, `ProcessPoolExecutor` marks the whole pool broken, so **every** job in flight or queued in that
  pool fails with "worker process stopped unexpectedly", not only the job of the dead worker.
- If the worker cannot open or read the job store before the job starts, the job fails with "internal error
  while planning" (the server's done-callback writes it), so a job never stays `queued` with nothing to run it.
- Ctrl-C stops running jobs at once (workers ignore SIGINT, the server terminates them). Those jobs are
  marked "server restarted" on the next start. At shutdown uvicorn may print a `resource_tracker` warning
  about "leaked semaphore objects"; it comes from terminating the pool workers and is harmless.
- The events DB is opened per request, in the request's own thread. The engine's read-only connection cannot be
  shared across threads.
- If the engine finds no schedule it retries with finer boxes, up to `search_eps_retries` times (currently 2,
  in `engine/optimiser/config/physio_v1.yaml`); progress restarts from 0 on each retry.

## Deploying the API on Vercel

The repository is deployed as two Vercel projects: the web app (root directory `web`, configured by
`web/vercel.json`) and the API, configured by the root `vercel.json` and `pyproject.toml`. Vercel runs the API as
one Python function loaded from `api/vercel_app.py` (`[tool.vercel] entrypoint = "api.vercel_app:app"`), which
builds the app in serverless mode whatever `STRIDEOPT_MODE` says. `vercel.json` gives the function
`maxDuration` 300 s and keeps `web/`, `tests/`, `benchmarks/`, `docs/`, `data/`, `scripts/`, `cli/` and `.github/`
out of its bundle; `engine/` (with its YAML config, catalogue JSON and fixture parameters) and `api/` stay in.

The owner's steps, in order (merge, the API project and its variables, its rate-limit rule of 10 plan requests
per IP address in 10 minutes, then the web project), what success looks like at each, and what to do when a check
fails, are in [`docs/deploying.md`](../docs/deploying.md). Vercel and CI use Python 3.12 (`.python-version`).
`scripts/check_live_stack.sh` runs this entrypoint locally with a live build of the web app, end to end.

## Dependencies

Only `fastapi`, `uvicorn` (runtime) and `httpx` (dev, for the test client) were added to `pyproject.toml`.
Starlette's test client prints "httpx is deprecated, install httpx2"; that one warning is filtered in
`tests/api/conftest.py` because httpx2 was not added.

## Decisions

| # | Decision |
|---|---|
| O1 | Default `eps_scale` is **2**. It was 4 until 2026-12-03: at 4, plans under-train badly (the under-trained reported 70.3 case averaged 2.93 sessions a week with no swims), while at 2 the same case averages 5.64 sessions and the plans measured below take about 7 s and about 16–21 s (single runs on one machine), well inside the 600 s job limit (decision RS-8). |
| O2 | HTTP `gender` is `male`/`female`; the accepted strings come from the strata endpoint. |
| O3 | The result has three fields beyond the contract: `baseline_finish_seconds`, `search_meta.eps_scale`, `search_meta.retries`. |
| O4 | Segments: brick segments are labelled by sport; a single-segment workout by its name; otherwise first is "Warm-up", last "Cool-down", middle ones the workout name. Recovery becomes its own row with target `"easy"`. |
| O5 | Jobs: pool plus cooperative stop (above). |
| O6 | Style and presentation choices were left to the implementer. |

Calls made without the owner (check these):

- `prepare_inputs` at POST time (422 instead of a late failed job).
- The strata endpoint lists only strata the events DB can plan for.
- `search_meta.eps` always has `swim_min`, `bike_min`, `run_min`; `null` for sports not in the event, and
  `null` overall in exact mode. `eps_scale` is the engine's final one, so it is halved after a retry.
- Single server process, documented rather than enforced.
- A 30 s read-side grace beyond the timeout.
- Stdlib `sqlite3` for the job store rather than SQLAlchemy.
- Progress restarts on eps retries.
- Rulings made during implementation: R7 (dead worker replaced), R8 (shutdown leaves jobs for restart
  recovery), R9 (JSON 500), R10 (events DB per request).
- These decisions live here, not in `docs/decisions.md`; copy them there at merge.

### eps_scale and speed

Measured on the contract example (a 16-week 70.3 block, 111 days, goal 7:00) with the full catalogue: one
`make_plan` run per scale in a fresh process on the development laptop, not through the API, with the peak
memory of the whole process:

| `eps_scale` | Time | Peak memory |
|---|---|---|
| 8 | about 0.6 s | 68 MB |
| 4 | about 1 s | 73 MB |
| 2 (default) | about 7 s | 133 MB |
| 1 | about 3 min (172 s) | 1.4 GB |

These are one search. Since 2026-12-06 a plan whose first search (cheapest label per box) misses the goal runs a
second search that keeps the fittest label per box, and the better plan is returned (decisions FB-1 to FB-5 in
`docs/decisions.md`). The contract example reaches its goal in the first search, so its time is unchanged (7.2 s at
scale 2, 2026-12-06); the same block with a 5:00 goal runs both and took 14.9 s. The second search stops at the
job's or the request's deadline and the first plan is returned, so the deadline cannot fail a plan once the first
search has finished.

An athlete below the event's reference training volume has wider ε box ranges and costs more: the
under-trained reported profile of the realistic-starting-estimate design (`cli/examples/profile_703_untrained.json`,
106 days) took 1.8 s at scale 4, about 16–21 s at scale 2 (single runs on one machine) and 546 s (3.9 GB) at
scale 1, close to the 600 s job limit, with one search. With the second search it took 23.0 s at scale 2
(2026-12-06); scale 1 was not measured again; there the job's deadline is expected to stop the second search.

At serverless mode's caps (a 24-week block, 168 days, at 20 h), scale 2, the generic races, the contract
example's benchmarks, one `plan_with_deadline` run per case in a fresh process on the development laptop
(2026-12-04), with the peak memory of the whole process:

| Race | Goal | Recent weekly hours (swim, bike, run) | Workouts | Time | Peak memory |
|---|---|---|---|---|---|
| `ironman_70_3` | 7:00 | 1.5, 4, 3 | 24 | about 32 s | 269 MB |
| `ironman_70_3` | 5:00 | 1.5, 4, 3 | 133 | about 40 s | 274 MB |
| `ironman_70_3` | 7:00 | 0.5, 1, 1 | 24 | about 43 s | 368 MB |
| `ironman_70_3` | 5:00 | 0.5, 1, 1 | 70 | about 50 s | 365 MB |
| `marathon` | 3:30 or 3:00 | 1.5, 4, 3 or 0, 0, 1 | 96–114 | under 1 s | 75 MB |

The worst case, about 50 s, leaves room under the 240 s run timeout on a slower single vCPU.

With the second search (decisions FB-1 to FB-5), the same caps measured again on 2026-12-06 (one
`plan_with_deadline` run per case with the 240 s timeout, fresh process, the same laptop under other load):

| Race | Goal | Recent weekly hours (swim, bike, run) | Searches | Time | Peak memory |
|---|---|---|---|---|---|
| `ironman_70_3` | 7:00 | 1.5, 4, 3 | 1 (goal reached) | 17.7 s | 216 MB |
| `ironman_70_3` | 5:00 | 1.5, 4, 3 | 2 | 51.1 s | 292 MB |
| `ironman_70_3` | 7:00 | 0.5, 1, 1 | 1 (goal reached) | 20.0 s | 279 MB |
| `ironman_70_3` | 5:00 | 0.5, 1, 1 | 2 | 70.0 s | 498 MB |

The worst case is now about 70 s. On a slower vCPU a plan that nears the timeout keeps its first search's plan
instead of failing. With the week rules
(decision TL-8 in `docs/decisions.md`), the four 70.3 cases took 21.7–24.8 s and 215–275 MB in a later run on
the same laptop, against 23.3–28.7 s and 214–291 MB without them in that run (through `make_plan`, one fresh
process per case); the marathon took 0.4 s.

Speed and quality are engine work for M4 and later.

**Why the contract example gives a sparse plan.** Its goal of 7:00 (25200 s) is easy for its benchmarks: the
predicted finish is about 5:46 and `qualified` is `true`. Once the goal is met, the optimiser minimises fatigue
(spec decision 2), so the plan is deliberately minimal: at `eps_scale` 8 it has 15 workouts in 111 days and no
swims. This follows from the objective as specified. A harder goal of 18000 s (5:00) gives a
full calendar: 107 workouts at `eps_scale` 8.

Separately, ε-mode is biased towards under-training (decision M3-16), so coarse scales can make plans sparser
than exact mode would.

## Relay to M6

- `gender` is `male`/`female`; take accepted gender and age-group strings from the strata endpoint.
- Extra fields: `baseline_finish_seconds`, `search_meta.eps_scale`, `search_meta.retries`.
- `search_meta.eps` always has the three keys, `null` for sports not in the event.
- Segment lists include `"Recovery"` rows with target `"easy"`; warm-up and cool-down show real targets.
- Progress may drop back towards 0 if the engine retries with finer boxes, up to `search_eps_retries` times
  (currently 2).
- The contract's example profile (goal 7:00) is easy for its benchmarks (`qualified: true`, predicted about
  5:46), so its plan is deliberately minimal: 15 workouts in 111 days, no swims. Use a goal of 18000 s to see a
  full calendar (107 workouts at `eps_scale` 8).
- The contract's example event `im703-port-macquarie` does not exist yet; the fixture events are the four
  generic races `10k`, `half_marathon`, `marathon` and `ironman_70_3`, and the four specific ones
  `synthetic-10k`, `synthetic-half-marathon`, `synthetic-marathon` and `synthetic-703`.

## Tests

`uv run pytest tests/api -q`. They use `eps_scale=8` and short blocks, and the fixture events DB. Serverless mode
is tested in `tests/api/test_serverless.py`, the run endpoint in `tests/api/test_run.py`.
