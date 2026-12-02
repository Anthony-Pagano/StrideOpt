# M5 — FastAPI service: design and plan

Branch `m5-api`, based on `m3-physio-model` at `ae17d10` (M3 final). `main` does not yet contain M3, so the
API cannot be built on it; this branch must merge after M3.

---

# Part 1 — Design

## Intent

Put an HTTP service in front of the finished engine so the M6 web UI can collect an athlete's profile, start a
plan, show progress and display or download the result. The API is a thin wrapper: it validates input, runs plan
generation as a background job, stores results, and formats them for display. **All planning logic stays in
`engine/`.**

The HTTP contract is fixed by the M5 brief §6 and shared with M6, which is being built against it in parallel.

## Goals

- Every endpoint in the contract, served by `uvicorn api.main:app`.
- Background jobs in a `ProcessPoolExecutor` (CPU-bound search), job state in SQLite, survives restarts.
- Clear 422 messages for every invalid profile, before a job is created.
- CSV and ICS exports.
- A test suite that runs in seconds, plus a real 16-week profile verified by hand.

## Non-goals

- Making the search faster or better. Measured on a 16-week 70.3 block with the full catalogue:
  `eps_scale` 8 → 2.4 s, 4 → 20 s, 2 → ~4–5 min; scale 1 is impractical. ε-mode is also biased towards
  under-training (decision M3-16). Both are engine work for M4 and later.
- Authentication, multiple users, job deletion or listing, rate limiting.
- Any change to `engine/`, `web/`, `benchmarks/`, scrapers or `ingest.py`.

## Anti-goals (a failure even if it works)

- Planning logic in `api/` (e.g. re-deriving targets or predictions instead of mapping the engine's).
- A stack trace or internal exception text in an HTTP response.
- A response that does not validate against the contract's pydantic models.
- A job left `running` or `queued` forever.

## Constraints

- Files: `api/**`, `tests/api/**`, this document; root `pyproject.toml` gains only `fastapi`, `uvicorn`
  (runtime) and `httpx` (dev, for the test client). `.gitignore` gains `data/` (the brief requires the job store
  to be gitignored).
- No engine change is needed. The brief's §5.4 reads: "If the engine's search has no progress hook, add an
  optional, backward-compatible parameter `progress_callback: Callable[[int, int], None] | None = None` (called
  with layers done and total layers)". The hook exists: `make_plan(..., progress=)` passes it to `solve`, which
  calls `progress(d + 1, D)` after every day. So nothing is added and `engine/` is untouched.
- The API runs as **one server process** (`uvicorn api.main:app`, no `--workers`). Startup recovery fails every
  unfinished job, so two processes sharing a job store would fail each other's live jobs. Documented in the README.
- Engine names stay as they are; all renaming happens in `api/`.

## Approaches considered (job execution and timeout)

`ProcessPoolExecutor` (fixed by the brief) cannot kill one running task.

1. **Chosen — pool + cooperative stop.** The worker writes its own status and progress to the jobs SQLite file.
   The progress callback (once per planned day) also checks a deadline and raises to stop the job, which is then
   marked failed. A server-side check on read also marks over-deadline `running` jobs failed, in case a single
   day hangs. Trade-off: a timed-out job's worker stays busy until the current day finishes (well under a second
   at the default scale).
2. Pool + workers send updates to the server over a queue; the server does all writes. Same behaviour, more
   moving parts (queue, listener thread), no gain: SQLite handles a few writers.
3. One process per job, killed on timeout. Cleanest timeout, but replaces the brief's `ProcessPoolExecutor`.

Owner picked 1.

## Owner decisions taken in brainstorming

| # | Decision |
|---|---|
| O1 | Default `eps_scale` for API jobs is **4** (≈20 s for 16 weeks), an env var. Placeholder until M4 measures or speeds up the engine. |
| O2 | HTTP `gender` values are `male` / `female`; the API maps them to the engine's `M` / `F`. `GET /api/events/{id}/strata` returns `["male", "female"]`. |
| O3 | The result carries three fields beyond the contract: `baseline_finish_seconds`, `search_meta.eps_scale`, `search_meta.retries`. M6 must be told. |
| O4 | Segment mapping: labels by position; recovery becomes its own row with target `"easy"`; warm-up and cool-down keep their engine targets (details below). |
| O5 | Job execution: approach 1 above. |
| O6 | Style and presentation choices are Claude's to make, as long as they do not change architecture. |

## Design

### Layout

```
api/
  __init__.py
  main.py        create_app(settings) -> FastAPI; module-level `app = create_app()`; routes, lifespan, error handlers
  settings.py    Settings (frozen dataclass) read from env vars
  schemas.py     pydantic models for every request and response (the HTTP contract)
  validation.py  profile checks → 422 messages; HTTP profile → engine Profile
  mapping.py     engine PlanResult → HTTP PlanResult (rest days, segment labels, recovery rows, eps dict)
  jobs.py        JobStore (stdlib sqlite3) and run_job (the worker function), JobTimedOut
  exports.py     CSV and ICS text from an HTTP PlanResult
  README.md
tests/api/
```

### Settings (env vars)

| Variable | Default | Meaning |
|---|---|---|
| `STRIDEOPT_EVENTS_DB` | `data/events.sqlite3` | Events database, opened read-only. Missing → the app refuses to start, naming the `optimiser events build-fixture --db` command. |
| `STRIDEOPT_JOBS_DB` | `data/jobs.sqlite3` | Job store; parent directory created if missing. |
| `STRIDEOPT_MAX_WORKERS` | `2` | Pool size. |
| `STRIDEOPT_JOB_TIMEOUT_S` | `600` | Per-job limit, counted from when the worker starts the job. |
| `STRIDEOPT_EPS_SCALE` | `4` | Box-size multiplier passed to `make_plan` (eps mode). |
| `STRIDEOPT_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins. |

Invalid values (non-numeric, ≤ 0) stop startup with a message naming the variable. Tests build `Settings`
directly and call `create_app(settings)`.

### Request validation (POST /api/plans)

1. Body shape (FastAPI/pydantic). `gender` is `Literal["male", "female"]`; `age_group` must be one of the
   engine's `AGE_GROUPS`; benchmark sports and their fields may be `null`.
2. Range checks, each a clear message: `goal_time_seconds > 0`; `0 < weekly_hours_ceiling ≤ 40`;
   `race_date > block_start_date`; block length 7–364 days (1 to 52 weeks).
3. `goal_event_id` exists in the events DB.
4. At least one benchmark present among the goal event's sports.
5. The profile converts to the engine's `Profile` (engine's own rules, e.g. bike needs FTP or 20-min power).
6. **Claude's call:** `prepare_inputs` is run once synchronously (milliseconds). Any `ValueError`/lookup error
   (e.g. no race-time distribution for that stratum, an impossible benchmark) becomes a 422 instead of a job that
   fails seconds later.

Every 422 body is `{"detail": "<string>"}`. A custom handler flattens FastAPI's list-of-errors into one string
(`"benchmarks.swim.css_200_seconds: Input should be greater than 0; …"`). This applies to all routes.

### Jobs

SQLite table `jobs`: `id` (uuid4 text, PK), `status`, `progress` (real), `error`, `profile_json`,
`result_json` (the engine's `PlanResult.model_dump(mode="json")`), `created_at`, `started_at`, `finished_at`.
WAL mode and a busy timeout; every operation uses its own short connection, so the server process and the workers
can all write.

- **POST**: validate → insert `queued` → `pool.submit(run_job, job_id, settings)` → `202 {"job_id"}`.
- **run_job** (top-level, picklable; runs in a worker):
  - `queued → running` only if the row is still `queued` (a restart may have failed it already). Sets `started_at`.
  - Loads config and catalogue, opens the events DB read-only, calls
    `make_plan(profile, session, config, catalogue, mode="eps", eps_scale=settings.eps_scale, progress=cb)`.
  - `cb(done, total)` writes `progress = done / total`, then raises `JobTimedOut` if past the deadline.
  - Success → `done`, progress 1.0, the result stored. `NoFeasibleSchedule` → `failed`,
    `"no feasible schedule: <engine message>"`. `JobTimedOut` → `failed`, `"timed out after 600 s"`. Any other
    exception → logged with traceback in the worker, `failed`, `"internal error while planning"`.
  - Every finishing write only applies while the row is `running`, so a job already failed by a restart or the
    read-side check is never overwritten.
- **Progress on ε retries:** when the engine retries with a finer box size, progress starts again from 0. That is
  honest; documented in the README.
- **Startup:** every `queued` or `running` row → `failed`, `"server restarted"`.
- **Read-side timeout check:** `GET /api/plans/{id}` on a `running` job whose `started_at` is older than
  timeout + 30 s grace marks it `failed`, `"timed out after 600 s"`.
- **Pool:** `ProcessPoolExecutor(max_workers, mp_context=spawn)` created in the app lifespan, shut down with
  `cancel_futures=True`. Spawn, not fork, because the server process has threads.

### Result mapping (engine → HTTP)

- Top level: `qualified`, `goal_seconds`, `predicted_finish_seconds`, `miss_seconds`, `predicted_splits`,
  `total_fatigue_cost`, `weekly_summary`, `model_provenance` pass through. Plus `baseline_finish_seconds` (O3).
- **Days:** a rest day becomes `workout_id: null`, `name: "Rest"`, `sport: "rest"`, `duration_min: 0`,
  `segments_absolute: []`. Others keep id, name, sport, duration.
- **Segments (O4):**
  - Label: a brick segment → its sport (`"Bike"` / `"Run"`); a workout with one segment → the workout name;
    otherwise first → `"Warm-up"`, last → `"Cool-down"`, any middle segment → the workout name.
  - Each engine segment gives one row: `label`, `duration_s`, `distance_m`, `target` (engine string, e.g.
    `"260 W"`, `"4:10/km"`, `"1:45/100m"`), `repeats`.
  - If `recovery_s > 0`, a second row follows: `label "Recovery"`, `duration_s = recovery_s`, same `repeats`,
    `target "easy"`.
- **search_meta:** `mode`, `layers`, `max_labels`, `runtime_s`, plus `eps_scale` and `retries` (O3). `eps` always
  has the three contract keys `swim_min`, `bike_min`, `run_min`: `eps_fitness_minutes[sport] × eps_scale` for the
  event's sports and `null` for the others (a marathon gives `{"swim_min": null, "bike_min": null, "run_min": 8}`
  at scale 4). `eps_scale` here is the one the engine reports — after ε retries that is the final, halved scale,
  not the configured one. `eps` is `null` in exact mode.
- Mapping happens on read, so stored results never need migrating when the mapping changes.

### Other endpoints

- `GET /api/health` → `{"status": "ok"}`.
- `GET /api/events` → every event: `id`, `name`, `event_type`, `location`, `sports` (from the engine's event-type
  registry).
- `GET /api/events/{id}/strata` → `{"genders": [...], "age_groups": [...]}`: only values the events DB can plan
  for at that event. For each engine stratum (gender × age group) the API calls the engine's
  `get_event_distributions` with the configured `events_min_n` / `events_min_n_pooled`. A gender is listed if
  any of its age groups works, an age group if it works for any gender. Genders are returned as `male`/`female`,
  in engine order. Unknown id → 404. With the synthetic fixture this is all 2 × 11. With real data (M7) it stops the
  UI offering a stratum that would only get a 422. This is how M6 learns the accepted strings (O2); POST
  re-checks the exact combination (validation step 6).
- `GET /api/plans/{id}` → status object; unknown → 404.
- Exports: unknown → 404; not `done` (including `failed`) → 409.
  - **CSV** (`text/csv`, attachment): header `date,sport,workout_name,duration_min,targets`; one row per day,
    rest included. `targets` joins segment rows with `"; "`, each as `"<label> <repeats × ><duration> @ <target>"`
    (e.g. `"Threshold 5 × 4 min @ 4:10/km"`, `"Recovery 5 × 2 min easy"`).
  - **ICS** (`text/calendar`, attachment), written by hand (no dependency): one all-day `VEVENT` per non-rest day,
    `SUMMARY` = workout name, `DESCRIPTION` = one segment per line, `UID` = `<job_id>-<date>@strideopt`;
    CRLF line endings, lines folded at 75 octets, text escaped per RFC 5545.
- CORS: `CORSMiddleware` with the configured origins.

### Tests (tests/api/)

- Fast engine configuration: `Settings(eps_scale=8)` (a 16-week block ≈ 2.5 s) and short blocks for most tests;
  the events DB is the existing `physio_fixtures.fixture_db_path()`.
- Contract: every response parsed by its `schemas.py` model; the contract's example profile (event id and gender
  swapped for fixture values) is posted and polled to `done`.
- Lifecycle, restart recovery, timeout (worker-side and read-side), every 422 case, 404/409, CSV and ICS content,
  CORS header, progress values (`run_job` called in-process with a recording store).
- Mapping unit tests on hand-built engine results (labels, recovery rows, rest days, eps dict).

## For the owner to relay to M6

The contract's shape is unchanged; these are the agreed additions and clarifications M6 should know:

- `gender` is `male` / `female`; the accepted gender and age-group strings come from `GET /api/events/{id}/strata`.
- Extra fields: `baseline_finish_seconds`, `search_meta.eps_scale`, `search_meta.retries` (O3).
- `search_meta.eps` always has the three keys, `null` for sports not in the event.
- Segment lists include separate `"Recovery"` rows with target `"easy"`; warm-up and cool-down show real targets.
- Progress may drop back towards 0 if the engine retries with finer boxes, up to `search_eps_retries` times
  (currently 2, `engine/optimiser/config/physio_v1.yaml`).
- The contract's example profile has a goal of 7:00, which is easy for its benchmarks: predicted about 5:32,
  `qualified: true`. Once the goal is met the optimiser minimises fatigue (spec decision 2), so the plan is
  deliberately minimal: 15 workouts in 111 days and no swims. A goal of 18000 s gives a full calendar (107
  workouts at `eps_scale` 8). The ε-mode under-training bias (M3-16) is a separate caveat.
- The contract's example event `im703-port-macquarie` does not exist yet; the fixture events are `synthetic-703`
  and `synthetic-marathon`.

## Claude's calls (check these)

- Validation step 6 (`prepare_inputs` at POST time).
- The strata endpoint filters to strata the DB can plan for, rather than listing every engine stratum.
- `eps` keeps all three keys, with `null` for absent sports.
- Single server process, documented rather than enforced.
- Read-side grace of 30 s beyond the timeout.
- Stdlib `sqlite3` for the job store instead of SQLAlchemy (one table, cross-process writes, nothing gained).
- Progress restarts on ε retries.
- M5 decisions are recorded here and in `api/README.md`, not in `docs/decisions.md`, which is outside this
  milestone's allowed files; they can be copied there at merge.

## Left to the builder

Exact error wording, SQL details, test file split, CSV/ICS duration formatting details.

---

# Part 2 — Implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A FastAPI service in `api/` that runs the engine's `make_plan` as background jobs and serves the fixed M5/M6 HTTP contract.

**Architecture:** `api/main.py` builds the app (`create_app(settings)`). Requests are validated in `api/validation.py`. Jobs live in a stdlib-`sqlite3` `JobStore` (`api/jobs.py`) and run in a spawn-context `ProcessPoolExecutor` via `api/worker.py:run_job`, which writes its own progress and stops itself at the deadline. Stored engine results are mapped to the HTTP shape on read (`api/mapping.py`) and exported by `api/exports.py`.

**Tech Stack:** Python 3.12, FastAPI, uvicorn, pydantic 2, stdlib `sqlite3`, `concurrent.futures`, pytest + FastAPI `TestClient` (httpx).

**Spec:** Part 1 above.

## Global Constraints

- Change only `api/**`, `tests/api/**`, this file, `pyproject.toml` (add `fastapi`, `uvicorn` to `[project] dependencies`; `httpx` to the `dev` group — nothing else) and `.gitignore` (add `data/`). **Never** edit `engine/**`, `cli/**`, `web/**`, `benchmarks/**`.
- All HTTP paths start with `/api`; JSON is snake_case; dates are ISO `YYYY-MM-DD`.
- Every error body is `{"detail": "<string>"}`; never a stack trace or exception class name.
- Every route declares a pydantic `response_model` from `api/schemas.py`; all schema models use `ConfigDict(extra="forbid")`.
- Env vars and defaults exactly as Part 1's Settings table: `STRIDEOPT_EVENTS_DB=data/events.sqlite3`, `STRIDEOPT_JOBS_DB=data/jobs.sqlite3`, `STRIDEOPT_MAX_WORKERS=2`, `STRIDEOPT_JOB_TIMEOUT_S=600`, `STRIDEOPT_EPS_SCALE=4`, `STRIDEOPT_CORS_ORIGINS=http://localhost:5173`.
- Fixed strings: restart error `"server restarted"`; timeout error `f"timed out after {timeout:g} s"`; unexpected error `"internal error while planning"`; dead worker `"worker process stopped unexpectedly"`; rest day name `"Rest"`; recovery label `"Recovery"`, target `"easy"`.
- Tests use the fast configuration: `eps_scale=8`, the events DB from `physio_fixtures.fixture_db_path()`, and short blocks except in the one contract-example test. `tests/api` as a whole should run in well under a minute.
- Run tests with `uv run pytest`. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Polling while a worker writes**: `GET /api/plans/{id}` every second during a run must never hit "database is locked". Test: two `JobStore` objects on one file interleave 200 writes and reads without error (Task 4).
2. **Benchmarks for sports outside the event** (e.g. a marathon profile that also sends bike and swim): accepted, and the plan still builds. Test in Task 3.
3. **A worker process that dies** (OOM kill, segfault): the job must become `failed`, not stay `running`. Test the future's done-callback with a future carrying `BrokenProcessPool` (Task 6).
4. **Non-ASCII text and separators in exports** (`×` in names, commas, semicolons, long descriptions): the CSV must quote correctly, and ICS folding must never split a UTF-8 character. Tests in Task 7.
5. **Block-length boundaries**: exactly 7 and exactly 364 days are accepted; 6 and 365 are refused. Tests in Task 3.

---

### Task 1: Scaffold — dependencies, settings, schemas, health, CORS, 422 format

**Files:**
- Modify: `pyproject.toml`, `.gitignore`
- Create: `api/__init__.py` (empty), `api/settings.py`, `api/schemas.py`, `api/main.py`
- Test: `tests/api/__init__.py` (empty), `tests/api/conftest.py`, `tests/api/test_app.py`

**Interfaces:**
- Produces:
  - `api.settings.Settings` — frozen, picklable dataclass: `events_db: Path`, `jobs_db: Path`, `max_workers: int`, `job_timeout_s: float`, `eps_scale: float`, `cors_origins: tuple[str, ...]`. `Settings.from_env(env: Mapping[str, str] = os.environ) -> Settings` raises `SettingsError(ValueError)` naming the variable for non-numeric or ≤ 0 values (`max_workers` must be an int ≥ 1).
  - `api.schemas`: `HealthOut`, `EventOut`, `StrataOut`, `ProfileRequest`, `JobCreated`, `JobStatusOut`, `SegmentOut`, `DayOut`, `WeekOut`, `ProvenanceOut`, `EpsOut`, `SearchMetaOut`, `PlanResultOut`, with the fields in Part 1 and the contract.
    - `ProfileRequest` reuses the engine's `Benchmarks` and `RecentWeeklyHours` models and has `gender: Literal["male", "female"]`, `age_group: str`, `goal_time_seconds: float = Field(gt=0)` and `weekly_hours_ceiling: float = Field(gt=0, le=40)`.
    - `GENDER_TO_ENGINE = {"male": "M", "female": "F"}` and its inverse `GENDER_FROM_ENGINE`.
  - `api.main.create_app(settings: Settings | None = None) -> FastAPI` (None → `Settings.from_env()`), plus a module-level `app = create_app()`. No I/O at import or in `create_app`; startup work goes in the lifespan (Tasks 2 and 6 fill it in).
  - `format_errors(errors: Sequence[Mapping]) -> str` joins `"<loc without the leading 'body'>: <msg>"` items with `"; "`. It lives in `api/main.py` for now; Task 3 moves it to `api/validation.py`.
- Test fixtures in `tests/api/conftest.py`: `api_settings(tmp_path) -> Settings` (fast config above, `max_workers=1`, `job_timeout_s=60`) and `client(api_settings)`, which yields `TestClient(create_app(api_settings))` used as a context manager.

- [ ] **Step 1: Add dependencies.** `uv add fastapi uvicorn` and `uv add --dev httpx`; add `data/` to `.gitignore`. Run `uv run pytest -q`: the existing suite still passes.
- [ ] **Step 2: Write failing tests** in `tests/api/test_app.py`:
  - `test_health` — `GET /api/health` → 200; `HealthOut.model_validate(r.json()).status == "ok"`.
  - `test_cors_allows_vite_origin` — `GET /api/health` with `Origin: http://localhost:5173` → header `access-control-allow-origin == "http://localhost:5173"`; with `Origin: http://evil.example` → header absent.
  - `test_cors_origins_from_env` — `Settings.from_env({"STRIDEOPT_CORS_ORIGINS": "http://a.test, http://b.test"}).cors_origins == ("http://a.test", "http://b.test")`.
  - `test_settings_defaults` — `Settings.from_env({})` equals the Global Constraints defaults (`Path("data/events.sqlite3")`, …, `eps_scale == 4.0`).
  - `test_settings_rejects_bad_values` — parametrised over `STRIDEOPT_MAX_WORKERS=0`, `STRIDEOPT_JOB_TIMEOUT_S=abc` and `STRIDEOPT_EPS_SCALE=-1`: `pytest.raises(SettingsError, match=<variable name>)`.
  - `test_422_detail_is_one_string` — register a throwaway `POST /api/_echo` that takes `ProfileRequest` on a `create_app(...)` instance, then post `{}` → 422, `isinstance(r.json()["detail"], str)`, `"goal_event_id" in detail`, and `"body" not in detail`.
- [ ] **Step 3: Run** `uv run pytest tests/api -q`: it fails (no `api` package).
- [ ] **Step 4: Implement** `settings.py`, `schemas.py` and `main.py`:
  - a FastAPI app with `CORSMiddleware(allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])`
  - a `RequestValidationError` handler returning `JSONResponse(422, {"detail": format_errors(exc.errors())})`
  - the `/api/health` route
- [ ] **Step 5: Run** `uv run pytest tests/api -q`: PASS. Then `uv run pytest -q`: the whole suite passes.
- [ ] **Step 6: Commit** `feat(api): scaffold, settings, schemas, health and CORS`.

### Task 2: Events and strata endpoints

**Files:**
- Modify: `api/main.py`
- Test: `tests/api/test_events.py`

**Interfaces:**
- Consumes: `Settings.events_db`, plus these engine names: `open_db(path, create=False)`, `list_events`, `event_type(name).sports`, `get_event_distributions(session, event_id, Stratum(g, a), min_n=, min_n_pooled=)`, `DistributionNotFound`, `EventNotFound`, `GENDERS`, `AGE_GROUPS`, `load_config().value("events_min_n" | "events_min_n_pooled")`, `load_catalogue()`.
- Produces:
  - The lifespan opens the events engine once into `app.state.events_engine` and sets `app.state.config = load_config()` and `app.state.catalogue = load_catalogue()`.
  - If `events_db` is missing or is not an events DB, startup raises a `RuntimeError` whose message names the path and the command `uv run optimiser events build-fixture --db <path>`.
  - A FastAPI dependency `get_session()` yields a `Session(app.state.events_engine)`.

- [ ] **Step 1: Write failing tests:**
  - `test_events_lists_fixture_events` — 200; each item validates with `EventOut.model_validate`; ids == `["synthetic-703", "synthetic-marathon"]` (engine order, by name). The 70.3 has `event_type == "ironman_70_3"`, `sports == ["swim", "bike", "run"]` and `location == "Nowhere"`; the marathon has `sports == ["run"]`.
  - `test_strata_for_fixture_event` — `GET /api/events/synthetic-703/strata` → a `StrataOut` with `genders == ["male", "female"]` and `age_groups == list(AGE_GROUPS)`.
  - `test_strata_leaves_out_unusable_strata` — monkeypatch `api.main.get_event_distributions` to raise `DistributionNotFound` for gender `"F"` → `genders == ["male"]`; age groups unchanged.
  - `test_strata_unknown_event_is_404` — the `detail` is a string that mentions the id.
  - `test_startup_refuses_missing_events_db` — with `events_db=tmp_path/"nope.sqlite3"`, entering `TestClient(...)` raises a `RuntimeError` matching `"build-fixture"`.
- [ ] **Step 2: Run** `uv run pytest tests/api/test_events.py -q`: it fails.
- [ ] **Step 3: Implement** the lifespan pieces and the two routes in `api/main.py`.
  - A gender is listed if any age group has distributions; an age group is listed if any gender does.
  - Both lists keep engine order; genders are converted with `GENDER_FROM_ENGINE`.
- [ ] **Step 4: Run** `uv run pytest tests/api -q`: PASS.
- [ ] **Step 5: Commit** `feat(api): events and strata endpoints`.

### Task 3: Profile validation

**Files:**
- Create: `api/validation.py`
- Modify: `api/main.py` (import `format_errors` from its new home)
- Test: `tests/api/test_validation.py`

**Interfaces:**
- Consumes: `ProfileRequest`, `GENDER_TO_ENGINE`, plus these engine names: `Event` (`session.get(Event, id)`), `event_type`, `Profile`, `AGE_GROUPS`, `prepare_inputs`, `PhysioModelV1(inputs, config)`, `ConfigError`.
- Produces:
  - `class ProfileInvalid(Exception)`; `str(e)` is the 422 message.
  - `check_profile(req: ProfileRequest, session: Session, config: Config, catalogue: Catalogue) -> Profile`, returning the engine profile. It checks, in order:
    1. dates
    2. block length
    3. the event exists
    4. a benchmark is present for one of the event's sports
    5. engine `Profile.model_validate` (pydantic errors flattened with `format_errors`)
    6. `prepare_inputs` + `PhysioModelV1`
  - In step 6, any `ValueError`/`LookupError` except `ConfigError` → `ProfileInvalid(str(e))`. `ConfigError` propagates, because it is a server fault.
  - `format_errors` moves here from `main.py`.

- [ ] **Step 1: Write failing tests.** They call `check_profile` directly with a `Session` on `fixture_db_path()`; a helper `req(**changes)` builds a valid 2-week 70.3 `ProfileRequest`.
  - `test_valid_profile_maps_to_engine_profile` — returns a `Profile` with `gender == "M"` and the same dates and goal.
  - `test_race_date_must_follow_block_start` — equal dates → `ProfileInvalid` matching `"race_date must be after block_start_date"`.
  - `test_block_length_bounds` — parametrised: 6 days → match `"at least 1 full week"`; 365 days → match `"at most 52 weeks"`; 7 and 364 days → no error. (Review Focus 5)
  - `test_unknown_event` — `goal_event_id="nope"` → match `"unknown goal_event_id 'nope'"`.
  - `test_needs_a_benchmark_for_the_event` — all three benchmarks `None` → match `"at least one benchmark"`; a marathon with only a bike benchmark → the same error.
  - `test_missing_benchmarks_are_allowed` — a 70.3 with only `run` → returns a `Profile`.
  - `test_benchmarks_outside_the_event_are_accepted` — a marathon (`goal_time_seconds=13000`) with run, bike and swim benchmarks → returns a `Profile`. (Review Focus 2)
  - `test_engine_rule_surfaces_as_message` — bike `{"ftp_watts": None, "twenty_min_power_watts": None}` → `ProfileInvalid` mentioning `"ftp_watts or twenty_min_power_watts"`.
  - `test_unknown_age_group` — `age_group="29-31"` → `ProfileInvalid` mentioning `age_group`.
  - `test_unplannable_stratum` — monkeypatch `api.validation.prepare_inputs` to raise `DistributionNotFound("no 'total' distribution ...")` → `ProfileInvalid` with that text.
  - `test_config_error_is_not_a_422` — monkeypatch `prepare_inputs` to raise `ConfigError("x")` → `pytest.raises(ConfigError)`.
  - `test_schema_field_rules` — `ProfileRequest.model_validate` raises for `weekly_hours_ceiling` 0 and 40.5 (40 is accepted), `goal_time_seconds` 0, and `gender` `"M"`.
- [ ] **Step 2: Run** `uv run pytest tests/api/test_validation.py -q`: it fails.
- [ ] **Step 3: Implement** `api/validation.py`, and change `main.py` to import `format_errors` from it.
- [ ] **Step 4: Run** `uv run pytest tests/api -q`: PASS.
- [ ] **Step 5: Commit** `feat(api): profile validation with clear messages`.

### Task 4: Job store

**Files:**
- Create: `api/jobs.py`
- Test: `tests/api/test_jobs.py`

**Interfaces:**
- Produces:
  - `JobRow`, a frozen dataclass: `id, status, progress, error, profile_json, result_json, created_at, started_at, finished_at` (times are `float` epoch seconds or `None`).
  - `JobStore(path: Path)`:
    - On construction it creates the parent directory and the `jobs` table.
    - Every method opens its own connection with `timeout=30`, `PRAGMA journal_mode=WAL` and `PRAGMA busy_timeout=30000`.
    - All methods take an injected `now: float`; where they return a boolean, it says whether a row changed.
  - `JobStore` methods:
    - `create(profile_json: str, now: float) -> str` — returns a uuid4 string; status `queued`, progress 0.
    - `get(job_id: str) -> JobRow | None`
    - `start(job_id, now) -> bool` — only `queued → running`.
    - `set_progress(job_id, progress: float) -> None` — only while `running`.
    - `finish_done(job_id, result_json: str, now) -> bool` — only from `running`; sets progress 1.0.
    - `finish_failed(job_id, error: str, now) -> bool` — only from `queued` or `running`.
    - `fail_unfinished(error: str, now) -> int` — every `queued`/`running` row.
    - `fail_if_overdue(job_id, now, limit_s: float, error: str) -> bool` — only a `running` row with `now - started_at > limit_s`.
  - `READ_GRACE_S = 30.0`.

- [ ] **Step 1: Write failing tests:**
  - `test_lifecycle` — create → `queued`, progress 0; start → `running`, `started_at` set; `set_progress(0.5)`; `finish_done` → `done`, progress 1.0, result stored, `finished_at` set.
  - `test_start_only_from_queued` — after `finish_failed`, `start` returns False and the status stays `failed`.
  - `test_finishing_writes_do_not_overwrite_a_failed_job` — running → `fail_unfinished("server restarted")` → `finish_done` returns False, `set_progress` leaves progress unchanged, and the error stays `"server restarted"`.
  - `test_fail_unfinished_counts` — one queued, one running and one done row → returns 2; the done row is untouched.
  - `test_fail_if_overdue` — started at `now=100`: at `now=100+limit` → False; at `now=100+limit+1` → True and the error is stored.
  - `test_get_unknown_is_none`.
  - `test_persists_across_instances` — a second `JobStore(same path)` reads the row.
  - `test_concurrent_writer_and_reader` — two stores on one file; a thread calls `set_progress` 200 times while the main thread calls `get` 200 times; no exception. (Review Focus 1)
- [ ] **Step 2: Run** `uv run pytest tests/api/test_jobs.py -q`: it fails.
- [ ] **Step 3: Implement** `api/jobs.py`.
- [ ] **Step 4: Run** the same command: PASS.
- [ ] **Step 5: Commit** `feat(api): SQLite job store`.

### Task 5: Worker and result mapping

**Files:**
- Create: `api/worker.py`, `api/mapping.py`
- Test: `tests/api/test_worker.py`, `tests/api/test_mapping.py`

**Interfaces:**
- Consumes: `JobStore`, `Settings`, plus these engine names: `make_plan`, `PlanResult`, `PlanDay`, `SegmentTarget`, `Profile`, `NoFeasibleSchedule`, `load_config`, `load_catalogue`, `open_db(create=False)`.
- Produces:
  - `api.worker.JobTimedOut(Exception)`.
  - `run_job(job_id: str, settings: Settings) -> None` — top-level and picklable; it never raises.
    - It reads the row's `profile_json` (the **engine** `Profile` JSON) and calls `start`; if `start` returns False it stops there.
    - It calls `make_plan(profile, session, config, catalogue, mode="eps", eps_scale=settings.eps_scale, progress=cb)`.
    - `cb(done, total)` calls `set_progress(done / total)`, then raises `JobTimedOut` once `time.monotonic()` passes the deadline.
    - Outcomes and error strings are as in Part 1 and Global Constraints. `NoFeasibleSchedule` gives `f"no feasible schedule: {e}"`. Any other exception is logged with `logger.exception` on `logging.getLogger("api.worker")`.
    - On success it stores `result.model_dump_json()`.
  - `api.mapping.to_http_result(result: PlanResult, eps_minutes: Mapping[str, float]) -> PlanResultOut` and `segment_rows(day: PlanDay) -> list[SegmentOut]` implement Part 1's "Result mapping" exactly. `eps_minutes` is `config.value("eps_fitness_minutes")`.

- [ ] **Step 1: Write failing mapping tests** in `tests/api/test_mapping.py`, building engine `PlanDay`/`SegmentTarget`/`PlanResult` objects by hand:
  - `test_rest_day` — an engine day with `workout_id="rest"` → `workout_id is None`, `name == "Rest"`, `sport == "rest"`, `duration_min == 0`, `segments_absolute == []`.
  - `test_interval_workout_labels_and_recovery` — workout "Threshold intervals" with three segments (900 s @ "6:00/km"; 4 × 360 s @ "4:10/km" with `recovery_s=120`; 780 s @ "6:00/km"):
    - labels are `["Warm-up", "Threshold intervals", "Recovery", "Cool-down"]`
    - the recovery row has `duration_s == 120`, `repeats == 4` and `target == "easy"`
    - the warm-up target is `"6:00/km"`
  - `test_single_segment_uses_workout_name` — one segment, name "Long ride" → one row labelled "Long ride".
  - `test_brick_labels_by_sport` — segments with sport bike, then run → labels `["Bike", "Run"]`.
  - `test_eps_for_triathlon_and_marathon` — eps mode, `eps_scale=4`, minutes `{"swim": 1, "bike": 2, "run": 2}`:
    - splits with swim/t1/bike/t2/run → `EpsOut(swim_min=4, bike_min=8, run_min=8)`
    - splits `{"run": ...}` → `EpsOut(swim_min=None, bike_min=None, run_min=8)`
    - exact mode → `eps is None`
  - `test_extra_fields_pass_through` — `baseline_finish_seconds`, `search_meta.eps_scale`, `search_meta.retries`, `miss_seconds` and the provenance list are preserved.
- [ ] **Step 2: Write failing worker tests** in `tests/api/test_worker.py`, with the real engine in-process, a 1-week 70.3 profile and `eps_scale=8`:
  - `test_run_job_done` — the row is `done` with progress 1.0; `PlanResult.model_validate_json(row.result_json)` has 7 days; `to_http_result(...)` validates.
  - `test_progress_is_reported_per_day` — monkeypatch `JobStore.set_progress` to record values → `[1/7, 2/7, …, 1.0]`.
  - `test_timeout` — `job_timeout_s=0` → `failed` with error `"timed out after 0 s"`.
  - `test_no_feasible_schedule` — monkeypatch `api.worker.make_plan` to raise `NoFeasibleSchedule("merged away")` → error `"no feasible schedule: merged away"`.
  - `test_unexpected_error_hides_details` — `make_plan` raises `RuntimeError("secret internals")` → the error is exactly `"internal error while planning"`, and `caplog` contains `"secret internals"`.
  - `test_skips_a_job_that_is_not_queued` — the row is already failed → `make_plan` (monkeypatched to record calls) is never called.
- [ ] **Step 3: Run** `uv run pytest tests/api/test_mapping.py tests/api/test_worker.py -q`: it fails.
- [ ] **Step 4: Implement** `api/mapping.py` and `api/worker.py`.
- [ ] **Step 5: Run** `uv run pytest tests/api -q`: PASS.
- [ ] **Step 6: Commit** `feat(api): background worker and result mapping`.

### Task 6: Plan endpoints, process pool and restart recovery

**Files:**
- Modify: `api/main.py`, `tests/api/conftest.py` (add helpers)
- Test: `tests/api/test_plans.py`

**Interfaces:**
- Consumes: Tasks 2–5.
- Produces:
  - Lifespan additions:
    - `app.state.store = JobStore(settings.jobs_db)`, then `store.fail_unfinished("server restarted", time.time())`.
    - `app.state.pool = ProcessPoolExecutor(settings.max_workers, mp_context=multiprocessing.get_context("spawn"))`.
    - On shutdown: `pool.shutdown(wait=False, cancel_futures=True)`, then dispose of the events engine.
  - `POST /api/plans`:
    1. `check_profile`; `ProfileInvalid` → 422.
    2. `store.create(profile.model_dump_json(), now)`.
    3. `pool.submit(run_job, job_id, settings)`, with `future.add_done_callback(job_done_callback(store, job_id))`.
    4. Return `202 JobCreated`.
  - `job_done_callback(store: JobStore, job_id: str) -> Callable[[Future], None]` — if the future raised (e.g. `BrokenProcessPool`), calls `finish_failed(job_id, "worker process stopped unexpectedly", now)`.
  - `GET /api/plans/{job_id}`:
    - unknown id → 404
    - if the job is `running`, first calls `fail_if_overdue(job_id, now, settings.job_timeout_s + READ_GRACE_S, f"timed out after {timeout:g} s")`
    - returns `JobStatusOut`, with `result = to_http_result(...)` only when the job is `done`
  - Test helpers:
    - `profile_body(**changes) -> dict` — the contract example with `goal_event_id="synthetic-703"` and `gender="male"`, dates shortened to 1 week unless overridden.
    - `wait_for(client, job_id, timeout_s=90) -> dict` — polls every 0.2 s, validates each poll with `JobStatusOut`, and returns the final body.

- [ ] **Step 1: Write failing tests:**
  - `test_contract_example_profile_runs_to_done` — the contract's full example (`2027-01-04` → `2027-04-25`, 10 h, benchmarks as in the contract), with the event id and gender swapped for fixture values:
    - POST → 202, and `JobCreated` validates
    - `wait_for` ends with `done`, `progress == 1.0` and `error is None`
    - `PlanResultOut` validates; there are 111 days; `search_meta.eps_scale == 8`
  - `test_status_progression` — the statuses seen while polling are a subsequence of `queued, running, done`, and progress never exceeds 1.
  - `test_post_422_cases` — parametrised over each Task 3 rule plus the schema rules (ceiling 0 and 41, goal 0, gender `"M"`) → 422 with a string `detail` mentioning the field or rule; no job row is created.
  - `test_unknown_job_is_404` — a random uuid and `"not-a-uuid"` both → 404 with a string detail.
  - `test_restart_marks_unfinished_failed` — insert a `queued` and a `running` row with `JobStore` on the settings' path, then start the app → both are `failed` with `"server restarted"`.
  - `test_jobs_survive_restart` — a `done` job created in one `TestClient` session is still `done`, with its result, in a second one.
  - `test_read_side_timeout` — a `running` row with `started_at = time.time() - 1000` and `job_timeout_s=60` → GET shows `failed` with `"timed out after 60 s"`.
  - `test_dead_worker_fails_the_job` — a `Future` with `set_exception(BrokenProcessPool())` passed to `job_done_callback(store, id)` → the row is `failed` with `"worker process stopped unexpectedly"`. (Review Focus 3)
- [ ] **Step 2: Run** `uv run pytest tests/api/test_plans.py -q`: it fails.
- [ ] **Step 3: Implement** in `api/main.py`.
- [ ] **Step 4: Run** `uv run pytest tests/api -q`: PASS.
- [ ] **Step 5: Commit** `feat(api): plan jobs, polling and restart recovery`.

### Task 7: CSV and ICS exports

**Files:**
- Create: `api/exports.py`
- Modify: `api/main.py`
- Test: `tests/api/test_exports.py`

**Interfaces:**
- Consumes: `PlanResultOut`, `SegmentOut`, `JobStore`, `to_http_result`.
- Produces:
  - `segment_text(seg: SegmentOut) -> str` gives `"<label> [<repeats> × ]<amount>[ @ <target>]"`:
    - the `N × ` part appears only when repeats > 1
    - the amount is `"<m> min"` when `duration_s` is a multiple of 60, otherwise `"<s> s"`, or `"<d> m"` for a distance
    - the target is written `" @ <target>"`, except `"easy"`, which is written `" easy"`
    - examples: `"Threshold intervals 4 × 6 min @ 4:10/km"`, `"Recovery 4 × 2 min easy"`, `"Warm-up 15 min @ 6:00/km"`
  - `to_csv(result: PlanResultOut) -> str`:
    - `csv.writer` with `lineterminator="\n"`; header `date,sport,workout_name,duration_min,targets`
    - one row per day; `targets = "; ".join(segment_text(...))`, empty for rest
  - `to_ics(job_id: str, result: PlanResultOut, stamp: datetime) -> str`:
    - calendar lines `BEGIN:VCALENDAR`, `VERSION:2.0`, `PRODID:-//StrideOpt//Plan//EN` and `CALSCALE:GREGORIAN`
    - one `VEVENT` per non-rest day, with:
      - `UID:<job_id>-<YYYYMMDD>@strideopt`
      - `DTSTAMP:<stamp in UTC as YYYYMMDDTHHMMSSZ>`
      - `DTSTART;VALUE=DATE:<YYYYMMDD>` and `DTEND;VALUE=DATE:<next day>`
      - `SUMMARY:<name>`
      - `DESCRIPTION:<segment texts joined by "\n">`
    - text escaping per RFC 5545: `\\`, `\;`, `\,`, and newline → `\n`
    - CRLF line endings; lines folded so none exceeds 75 octets, continuation lines start with one space, and a UTF-8 character is never split
  - Routes `GET /api/plans/{id}/export.csv` (`text/csv; charset=utf-8`) and `/export.ics` (`text/calendar; charset=utf-8`):
    - each sends `Content-Disposition: attachment; filename="strideopt-plan-<id>.<ext>"`
    - unknown id → 404; status not `done` → 409 with `"plan is not ready: status is <status>"`
    - `stamp` is the job's `finished_at`

- [ ] **Step 1: Write failing tests.** Unit tests use a hand-built `PlanResultOut` with a rest day, an interval run and a brick; endpoint tests reuse one finished 1-week job.
  - `test_segment_text_examples` — the three examples above, plus a 90 s segment (`"… 90 s …"`) and a distance segment (`"… 400 m …"`).
  - `test_csv_rows` (Review Focus 4):
    - the header is exact
    - the rest row is `[date, "rest", "Rest", "0", ""]`
    - an interval row's targets are joined by `"; "`
    - a name containing a comma and `"×"` round-trips through `csv.reader`
  - `test_ics_structure`:
    - CRLF everywhere, and one `VEVENT` per non-rest day
    - `DTSTART;VALUE=DATE:20270105` and `DTEND;VALUE=DATE:20270106`
    - `SUMMARY` is the workout name, and the description unfolds to the segment texts
  - `test_ics_escapes_and_folds` (Review Focus 4):
    - a name containing `,` and `;` is escaped
    - a description longer than 75 octets, made of `"×"` characters, folds into lines of at most 75 octets that each decode as UTF-8
    - unfolding restores the text
  - `test_export_endpoints` — for a finished job, CSV → 200 with `text/csv`, the attachment header and one data row per day; ICS → 200 with `text/calendar`.
  - `test_export_404_and_409` — an unknown id → 404 for both; a `queued` row and a `failed` row → 409 for both.
- [ ] **Step 2: Run** `uv run pytest tests/api/test_exports.py -q`: it fails.
- [ ] **Step 3: Implement** `api/exports.py` and the routes.
- [ ] **Step 4: Run** `uv run pytest tests/api -q`: PASS.
- [ ] **Step 5: Commit** `feat(api): CSV and ICS exports`.

### Task 8: README and end-to-end check with uvicorn

**Files:**
- Create: `api/README.md`

- [ ] **Step 1: Write `api/README.md`** covering:
  - how to build the events DB (`uv run optimiser events build-fixture --db data/events.sqlite3`)
  - how to run the server (`uv run uvicorn api.main:app`, as a single process with no `--workers`)
  - the env-var table and the endpoint list
  - the M5 decisions: O1–O6 and Claude's calls from Part 1, including the progress reset on ε retries and `eps_scale` 4 as a placeholder until M4
  - **"Engine changes: none"**: the progress hook the brief's §5.4 asked for already existed (`make_plan(progress=)`)
- [ ] **Step 2: End-to-end check.**
  1. Build the fixture DB into `data/` and start `uv run uvicorn api.main:app --port 8765` in the background.
  2. With `curl`, call health, events and strata.
  3. POST the 16-week contract example (fixture event id, `male`) and poll until `done`; expect about 20 s at the default scale.
  4. Download `export.csv` and `export.ics`. Check that the CSV has 112 lines (header + 111 days) and the ICS has one `BEGIN:VEVENT` per non-rest day.
  5. Stop the server, and record the commands and results in the task report.
- [ ] **Step 3: Run** `uv run pytest -q`: the whole suite passes; paste the summary line.
- [ ] **Step 4: Commit** `docs(api): README with run instructions, settings and decisions`.
