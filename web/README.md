# StrideOpt web

The web app for StrideOpt, an endurance-training plan optimiser. It walks an athlete through a short questionnaire, asks the API to build a plan, and shows the result as a calendar, with workout detail and CSV/ICS exports.

Stack: Vite, React, TypeScript, Tailwind, React Router, TanStack Query, React Hook Form and zod.

## Setup

Requires Node 22.

```sh
cd web
npm ci
npm run dev
```

`npm run dev` serves the app on <http://localhost:5173> against the built-in mock API, so Python is not needed.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | App on 5173 against the mock (`.env.development` sets `VITE_USE_MOCK=true`). |
| `npm run dev:real` | App against the real API at `VITE_API_BASE_URL`. |
| `npm run build` | Type-check and build to `dist/`. |
| `npm run build:demo` | The same build with the mock API on (`VITE_USE_MOCK=true`): the static demo of precomputed plans, for local use. |
| `npm run build:live` | The live site's build: sync mode against the real API (`VITE_API_MODE=sync`, `VITE_USE_MOCK=false`). Needs `VITE_API_BASE_URL`, starting with `https://` or `http://`; without it, or without the scheme, the build fails with a message saying so. |
| `npm run typecheck` | `tsc -b`. |
| `npm run lint` | ESLint (typescript-eslint strict, react-hooks, jsx-a11y). |
| `npm test` | Vitest unit, component and contract tests. |
| `npm run e2e` | Playwright against the mock, desktop (1280 px) and mobile (375 px), plus the sync-mode test (desktop). |
| `npm run e2e:real` | The same Playwright test against an already-running real API (desktop only). |
| `npm run api:snapshot` | Refresh `openapi.json` from a running API. |
| `npm run api:types` | Regenerate `src/api/schema.d.ts` from `openapi.json`. |
| `npm run test:fixtures` | Regenerate the hand-made sample plans the unit tests use, in `src/test/`. |
| `npm run screenshot` | Regenerate the README's screenshot, `docs/images/plan-calendar.png` (the mock's 70.3 plan at 1280 px: its header and weeks 5–9 of the calendar, with a row saying weeks 1–4 are not shown; from a dev server on a free port; needs the Playwright browser). |

The first time you run Playwright, install its browser with `npx playwright install chromium`.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` | API origin. A trailing slash is removed. |
| `VITE_USE_MOCK` | `true` in `.env.development` | `true` starts the mock API (MSW service worker) before the app renders and shows the demo banner. |
| `VITE_API_MODE` | `jobs` | How the app plans: `jobs` or `sync` (see "Two API modes"). Any other value means `jobs`. |

## Two API modes

- **`jobs`** (the default): "Generate plan" posts the profile to `POST /api/plans`, which starts a job, and the plan page `/plans/<job id>` polls `GET /api/plans/<job id>` with a progress bar until the plan is done; exports are downloaded by job id. This is how `npm run dev:real` works against a local API in server mode (`uv run uvicorn api.main:app`), and how `npm run dev` works against the mock.
- **`sync`** (`VITE_API_MODE=sync`, the live site): "Generate plan" sends one request, `POST /api/plans/run`, which plans inside the request and returns the finished plan. While it is in flight the generating screen says "Planning your block… this can take up to a minute." (no percentage: the request reports no progress), adding "Still planning — long blocks take longer." after 90 s; Cancel aborts the request (the server may keep planning) and returns to the review step. The plan is kept in this browser's `localStorage` (key `strideopt.plans`, each entry with a `schema_version`, `STORED_PLAN_VERSION` in `src/plan/planStore.ts`, pinned with a hash of `PlanResultOut`'s schema in `openapi.json` so that a test fails when the schema changes without a new version; an entry of another version, or whose plan lacks what the plan view reads, counts as absent and is removed) under a new random id, with the 10 most recent plans kept and the oldest dropped, and shown at `/plans/<id>`, which reads it from there: a reload works, while a link opened in another browser shows "Plan not found" and says plans are kept only in the browser that made them. If the browser cannot store the plan (storage unavailable or full), the plan is kept in the page's memory and a line under its header says it will not survive a reload. The exports post the plan to `POST /api/exports/plan.csv` or `.ics`, and the files get the same names as a job's (`strideopt-plan-<id>.csv`).

In sync mode a validation 422 returns to the review step with its message, as in jobs mode. A deployment's caps (the API's serverless mode refuses blocks over 24 weeks and weekly hours over 20; the app reads the refusal, never the numbers) open the step that sets the answer, "Training block" for `"field": "block_weeks"` or "Weekly hours" for `"field": "weekly_hours"`, with the API's sentence (without `field`, the sentence's start decides). "No feasible schedule" shows "We couldn't build a plan" with the API's message and "Change my answers", back to the review step with the answers kept (the same answers would fail again). A timeout (504, the API's or Vercel's) shows the same screen with both "Change my answers" and "Try again" (the same answers will likely time out again). Anything else (the planner busy (503), Vercel's rate limit (429, shown as "Too many plans have been requested from your connection recently. The limit resets within 10 minutes; please try again then."), a server or network error) shows the same screen with "Try again", which sends the same profile again. In sync mode a network error reads "Couldn't reach the planner. It may be busy, or too many plans were requested from your connection recently (the limit resets within 10 minutes). Please try again shortly.": Vercel's 429 carries no CORS headers, so the browser may report it as a network error (jobs mode keeps "Can't reach the StrideOpt API at … Is it running?", for a local API).

The mock serves both modes, so `VITE_API_MODE=sync npm run dev` runs sync mode against it. Against a real API, sync mode works with either API mode, since `POST /api/plans/run` exists in both: for example `VITE_API_MODE=sync npm run dev:real` against `uv run uvicorn api.vercel_app:app` (serverless mode, as on Vercel).

## The mock and its precomputed plans

The mock serves real plans: for each distance, the optimiser's own plan for one sample athlete, computed offline at the API's default ε scale (2) against the synthetic field and mapped exactly as the API maps it. A plan request gets the precomputed plan for its race's distance (`10k`, `half_marathon`, `marathon` or `ironman_70_3`, by the race's event type), **unaltered**: the goal, predicted times, splits and targets are the sample athlete's, never adjusted to the goal or anything else the visitor entered. The plan page says so under the headline (of the visitor's answers only the race's distance is used, so a specific race gets its distance's plan) and names the sample athlete's goal and benchmarks; a banner on every page says the plans are real optimiser output for sample athletes, precomputed, and links to "Run it" in the README for running the optimiser itself.

| Race | Sample athlete | Block | Engine's plan |
|---|---|---|---|
| 10 km | 10 km in 50:00, 2.5 h running a week, ceiling 6 h; goal 49:00 | 10 weeks | 49:51, goal not reached |
| Half marathon | the same runner with 3.5 h a week, ceiling 7 h; goal 1:55:00 | 12 weeks | 1:55:17, goal not reached |
| Marathon | the same runner with 4 h a week, ceiling 9 h; goal 4:00:00 | 16 weeks | 4:04:02, goal not reached |
| 70.3 | `cli/examples/profile_703.json`'s benchmarks, recent hours, ceiling (10 h) and stratum; goal 5:30:00 | 10 weeks | 5:29:58, on track |

The 70.3 sample's predicted finish (5:29:58) is slower than its starting estimate (5:23:34, the plan's `baseline_finish_seconds`); that is how the engine produced it, and it is shown unaltered.

The plans and the athletes are written by `scripts/make_demo_plans.py` at the repository root (it needs the engine and the API package) into `src/demo/plans/` and `src/demo/athletes.json`. To regenerate them, from the repository root (about 10 s; the output is deterministic):

```sh
uv run python -m scripts.make_demo_plans
```

It prints each plan's predicted finish against its goal, sessions and hours a week, and planning time. The comment on `SAMPLE_ATHLETES` in the script says why each block length and recent volume was chosen: at ε scale 2, close alternatives open with weeks of a single short session (README, "Status and limits").

Two mock-only triggers, keyed on the seconds part of the goal time, show the error screens. The job takes about 6 s to finish.

| Goal time ends in | Result |
|---|---|
| `:02` | The job fails with "mock: no feasible schedule". |
| `:03` | The request is rejected with 422 "goal_time_seconds: mock validation error". |
| anything else | Done: the precomputed plan for the race's distance. |

For sync mode the mock also answers `POST /api/plans/run` with the same precomputed plan (`{goal_event_id, result}`), after 3 s in the browser so the planning screen shows (at once in unit tests); `:02` is a 422 "no feasible schedule: mock" and `:03` the same 422 as for a job. `POST /api/exports/plan.csv` and `.ics` turn the posted plan into the same files as a job's exports, named `strideopt-plan.csv` and `.ics`.

The mock's events mirror a freshly built events fixture, in the same order and with the same fields, each with a synthetic field. By default it lists the four generic races, in order of race distance: `10k` ("10 km"), `half_marathon` ("Half marathon"), `marathon` ("Marathon") and `ironman_70_3` ("70.3 triathlon"). With `?all=true` it also lists the fixture's specific races (`synthetic-10k`, `synthetic-703`, `synthetic-half-marathon`, `synthetic-marathon`), as the API does; a specific race gets the plan of its distance. A plan job's id comes from its distance (`demo-10k`, `demo-half_marathon`, `demo-marathon`, `demo-ironman_70_3`), so a plan link survives a reload and can be shared: in a page that did not create the job, `GET /api/plans/demo-<distance>` and its exports answer with that distance's plan as a finished job of the generic race. A failing (`:02`) job gets a random id and lives only in the page, so reloading it shows "Plan not found".

The unit tests that need known round numbers (a 7:00 goal, 2 minutes under or 3 over) use two hand-made 70.3 plans in `src/test/` (`npm run test:fixtures` regenerates them); the mock does not serve them.

## Deploying on Vercel

The site is two Vercel projects from this repository: this web app and the API. The owner's steps for both, in order, are in [`docs/deploying.md`](../docs/deploying.md); deploy the API project first, since the web build needs its URL.

`vercel.json` in this folder builds the live site as a static single-page app: `npm ci`, then `npm run build:live` (sync mode; neither the mock nor its precomputed plans are in the bundle, and the demo banner never shows), serving `dist/`, with a rewrite that sends every path except `/assets/…` and `/mockServiceWorker.js` to `index.html`, so a deep link such as `/plans/<id>` loads the app (the exception for the mock's service worker is no longer needed and does no harm). The project's root directory is `web`, and `VITE_API_BASE_URL` is the API project's URL; it is read at build time, and if it is unset the build fails with "VITE_API_BASE_URL is not set…" rather than shipping a site that calls `localhost` (and if it lacks `https://`, with "VITE_API_BASE_URL must start with https://…", rather than shipping a site that reads the address as one of its own paths).

To check the live build locally (any URL works for the build itself):

```sh
VITE_API_BASE_URL=http://localhost:8000 npm run build:live
npx vite preview --port 4173
```

with the API running on port 8000 and allowing that origin (`STRIDEOPT_CORS_ORIGINS=http://localhost:4173`); `scripts/check_live_stack.sh` at the repository root does all of this on free ports and runs a plan through it in a real browser. `vite preview` falls back to `index.html` for unknown paths as the rewrite does. `npm run build:demo` still builds the demo of precomputed plans, for local use.

## The race's field

Under the goal race and on the review step, one sentence says what the race is compared against today: a synthetic field (`field_synthetic`), or the number of real races, their years (contiguous years as a range, such as "2015–2017, 2019") and the source. A race whose type has no field (`field_races` 0) gets no sentence. These describe what a new plan will use.

The plan view states the field the plan was computed against, as recorded in the result's `field`, directly under the headline (and again in "Model assumptions"); it never describes the current field instead, which a later ingest may have changed. A plan made before plans recorded their field says "The field this plan was compared against was not recorded." The header also names the race, found from the job status's `goal_event_id` in the list of every event (`GET /api/events?all=true`, so a plan for a specific race is covered too); if the race is no longer listed or the list cannot be loaded, it shows the race's id.

## Running against the real API

From the repository root:

```sh
mkdir -p data
uv run optimiser events build-fixture --db data/events.sqlite3
uv run uvicorn api.main:app
```

Then, in `web/`:

```sh
npm run dev:real
```

`api/README.md` describes the API and its configuration in more detail.

## Refreshing API types

With the API running:

```sh
npm run api:snapshot && npm run api:types
```

`openapi.json` is a committed snapshot of the API schema. Types come from the generated `src/api/schema.d.ts` through `src/api/types.ts`; don't hand-write response shapes.

## Tests

- **Unit and component tests** (`npm test`): Vitest, React Testing Library and an MSW node server that shares its handlers with the browser mock. They run with `TZ=America/Los_Angeles` to expose local-time bugs.
- **Contract test:** validates the precomputed plans, the sample athletes, the hand-made test plans and every mock response, the sync mode's run and export endpoints included, against the schemas in `openapi.json`. If the snapshot is refreshed and the contract changes, the mock fails loudly.
- **End-to-end** (`npm run e2e`): one Playwright test of the full flow (onboarding, generating, plan, workout detail, both exports, a reload of the plan), run at 1280 px and 375 px. It runs axe on each screen and fails on serious or critical violations. A second test, mock only, opens `/plans/demo-marathon` in a fresh page. The `sync` project (desktop only) runs `e2e/sync.spec.ts` against a sync-mode build with the mock (`VITE_API_MODE=sync`, built to `dist-e2e-sync/` and served by `vite preview` on port 5174, since Vite allows one dev server per project): questionnaire, planning screen, plan, reload, CSV export, and the "Plan not found" sentence for an unknown id.
- **`npm run e2e:real`:** the same test against a running real API, desktop only, with a longer timeout because real plans take about 20 s. Start the API as described above first.

## Known contract differences

Verified against the real API; the full report with evidence is the "Contract report" at the end of `docs/plans/m6-web-plan.md`. `npm run e2e:real` passes. The backend is not changed; the suggestions are for the owner. "The contract" is `docs/spec.md` section 10.1; the OpenAPI snapshot (`openapi.json`) is what the API publishes.

**The API differs from its own OpenAPI schema**

- **Error bodies are a string.** 422 is declared as a list of validation errors, but the API sends `{"detail": "<string>"}` (`POST /api/plans/run` declares its 422 as `{detail, field?}`, which it sends). Observed for 422, 404 and 409; 500 was not provoked, and its body comes from the source (`{"detail": "internal server error"}`). The client reads `detail` when it is a string and otherwise falls back to a status-based message. Suggested: declare the error body as `{detail: string}`.
- **Undeclared 404.** The job-status, export and `GET /api/events/{id}/strata` routes return 404 (and the exports 409) but declare only 200 and 422. The client reads the `detail` string. Suggested: declare them.
- **`Content-Disposition` is not exposed through CORS.** The export responses send it, but there is no `Access-Control-Expose-Headers`, so a cross-origin `fetch` can't read it. The client builds the same name itself (`strideopt-plan-{jobId}.csv` / `.ics`). Suggested: `expose_headers=["Content-Disposition"]` in the CORS middleware.

**The API and its schema agree, but differ from the spec** (declared in the OpenAPI, harmless, tolerated by the UI; the suggestion is to update the spec, no backend change)

- Extra fields: `baseline_finish_seconds`; `search_meta.eps_scale` and `retries`; `eps` (and its per-sport entries) may be null.
- `predicted_splits` is a map of the event's sports, not the fixed `{swim, t1, bike, t2, run}`.
- Segments carry `label`, and `duration_s` / `distance_m` instead of `duration` / `distance`.

**Informational**

- Job status values are `queued`, `running`, `done` and `failed`. The request body uses `goal_event_id`, `race_date` and `age_group`, and extra fields are rejected.
- The `error` shape of a `failed` job was not observed (it could not be provoked); the client relies on the schema.
