# StrideOpt API (M5)

A FastAPI service in front of the planning engine. It validates a profile, runs plan generation as a
background job, stores the job state in SQLite, and serves the result as JSON, CSV or ICS. All planning logic
stays in `engine/`; `api/` only validates, schedules jobs and maps the engine result to the HTTP contract.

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

If the events DB is missing the app refuses to start and names the `build-fixture` command.

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `STRIDEOPT_EVENTS_DB` | `data/events.sqlite3` | Events database, opened read-only. |
| `STRIDEOPT_JOBS_DB` | `data/jobs.sqlite3` | Job store; parent directory is created if missing. |
| `STRIDEOPT_MAX_WORKERS` | `2` | Worker processes in the pool. |
| `STRIDEOPT_JOB_TIMEOUT_S` | `600` | Per-job limit, counted from when the worker starts the job. |
| `STRIDEOPT_EPS_SCALE` | `4` | Box-size multiplier passed to `make_plan` (eps mode). |
| `STRIDEOPT_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins. |

A non-numeric value or one that is 0 or less stops startup with a message naming the variable.

## Endpoints

| Method and path | Result |
|---|---|
| `GET /api/health` | `{"status": "ok"}` |
| `GET /api/events` | Events: `id`, `name`, `event_type`, `location`, `sports`. |
| `GET /api/events/{id}/strata` | `{"genders": [...], "age_groups": [...]}`, only values the events DB can plan for. Unknown id: 404. |
| `POST /api/plans` | Validates the profile, creates a job, returns `202 {"job_id"}`. |
| `GET /api/plans/{id}` | Status, `progress` (0 to 1), `error`, and `result` when done. Unknown id: 404. |
| `GET /api/plans/{id}/export.csv` | `date,sport,workout_name,duration_min,targets`, one row per day, rest included. |
| `GET /api/plans/{id}/export.ics` | One all-day `VEVENT` per non-rest day. |

Exports: unknown id 404; job not `done` (queued, running or failed) 409. Every error body is
`{"detail": "<string>"}`, including 422 (all problems joined in one string) and 500 (`"internal server error"`,
traceback only in the server log).

`gender` is `male` or `female` (mapped to the engine's `M`/`F`). `POST` runs the engine's `prepare_inputs` once
before creating the job, so an unplannable stratum or benchmark gives a 422 now, not a failed job later.

## Jobs

- A `ProcessPoolExecutor` (spawn, not fork) runs `run_job`. The worker writes its own status and progress to the
  jobs SQLite file (stdlib `sqlite3`, WAL, one short connection per operation).
- Timeout is cooperative: the progress callback (once per planned day) raises when past the deadline, and the
  job is marked failed. `GET /api/plans/{id}` also fails a `running` job older than timeout + 30 s.
- A dead worker process is replaced automatically: a broken pool is recreated on the next submit.
- Ctrl-C stops running jobs at once (workers ignore SIGINT, the server terminates them). Those jobs are
  marked "server restarted" on the next start.
- The events DB is opened per request, in the request's own thread. The engine's read-only connection cannot be
  shared across threads.
- If the engine retries with finer boxes, progress restarts from 0.

## Dependencies

Only `fastapi`, `uvicorn` (runtime) and `httpx` (dev, for the test client) were added to `pyproject.toml`.
Starlette's test client prints "httpx is deprecated, install httpx2"; that one warning is filtered in
`tests/api/conftest.py` because httpx2 was not added.

## Decisions

| # | Decision |
|---|---|
| O1 | Default `eps_scale` is **4**. It is a placeholder until M4 measures or speeds up the engine. |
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

Measured on a 16-week 70.3 block with the full catalogue:

| `eps_scale` | Time |
|---|---|
| 8 | about 2.4 s |
| 4 (default) | about 20 s |
| 2 | about 4 to 5 min |
| 1 | impractical |

Speed and quality are engine work for M4 and later. ε-mode is biased towards under-training (decision M3-16),
so coarse scales can give sparse plans.

## Relay to M6

- `gender` is `male`/`female`; take accepted gender and age-group strings from the strata endpoint.
- Extra fields: `baseline_finish_seconds`, `search_meta.eps_scale`, `search_meta.retries`.
- `search_meta.eps` always has the three keys, `null` for sports not in the event.
- Segment lists include `"Recovery"` rows with target `"easy"`; warm-up and cool-down show real targets.
- Progress may drop back towards 0 once if the engine retries with finer boxes.
- The contract's example event `im703-port-macquarie` does not exist yet; the fixture events are
  `synthetic-703` and `synthetic-marathon`.

## Tests

`uv run pytest tests/api -q`. They use `eps_scale=8` and short blocks, and the fixture events DB.
