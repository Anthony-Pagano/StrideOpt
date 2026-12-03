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
| `npm run build:demo` | The same build with the mock API on (`VITE_USE_MOCK=true`): the static demo Vercel serves. |
| `npm run typecheck` | `tsc -b`. |
| `npm run lint` | ESLint (typescript-eslint strict, react-hooks, jsx-a11y). |
| `npm test` | Vitest unit, component and contract tests. |
| `npm run e2e` | Playwright against the mock, desktop (1280 px) and mobile (375 px). |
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

The mock's events mirror a freshly built events fixture, in the same order and with the same fields, each with a synthetic field. By default it lists the four generic races, in order of race distance: `10k` ("10 km"), `half_marathon` ("Half marathon"), `marathon` ("Marathon") and `ironman_70_3` ("70.3 triathlon"). With `?all=true` it also lists the fixture's specific races (`synthetic-10k`, `synthetic-703`, `synthetic-half-marathon`, `synthetic-marathon`), as the API does; a specific race gets the plan of its distance. A plan job's id comes from its distance (`demo-10k`, `demo-half_marathon`, `demo-marathon`, `demo-ironman_70_3`), so a plan link survives a reload and can be shared: in a page that did not create the job, `GET /api/plans/demo-<distance>` and its exports answer with that distance's plan as a finished job of the generic race. A failing (`:02`) job gets a random id and lives only in the page, so reloading it shows "Plan not found".

The unit tests that need known round numbers (a 7:00 goal, 2 minutes under or 3 over) use two hand-made 70.3 plans in `src/test/` (`npm run test:fixtures` regenerates them); the mock does not serve them.

## Deploying the demo on Vercel

`vercel.json` in this folder builds and serves the demo as a static single-page app: `npm ci`, then `npm run build:demo`, serving `dist/`, with a rewrite that sends every path except `/assets/…` and `/mockServiceWorker.js` to `index.html`, so a deep link such as `/plans/<id>` loads the app. To deploy, import the repository in Vercel and set the project's **Root Directory** to `web`; nothing else is needed (no environment variables, no server). The demo is live at <https://stride-opt.vercel.app>.

To check the build locally:

```sh
npm run build:demo
npx vite preview --port 4173
```

`vite preview` falls back to `index.html` for unknown paths as the rewrite does.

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
- **Contract test:** validates the precomputed plans, the sample athletes, the hand-made test plans and every mock response against the schemas in `openapi.json`. If the snapshot is refreshed and the contract changes, the mock fails loudly.
- **End-to-end** (`npm run e2e`): one Playwright test of the full flow (onboarding, generating, plan, workout detail, both exports, a reload of the plan), run at 1280 px and 375 px. It runs axe on each screen and fails on serious or critical violations. A second test, mock only, opens `/plans/demo-marathon` in a fresh page.
- **`npm run e2e:real`:** the same test against a running real API, desktop only, with a longer timeout because real plans take about 20 s. Start the API as described above first.

## Known contract differences

Verified against the real API; the full report with evidence is the "Contract report" at the end of `docs/plans/m6-web-plan.md`. `npm run e2e:real` passes. The backend is not changed; the suggestions are for the owner. "The contract" is `docs/spec.md` section 10.1; the OpenAPI snapshot (`openapi.json`) is what the API publishes.

**The API differs from its own OpenAPI schema**

- **Error bodies are a string.** 422 is declared as a list of validation errors, but the API sends `{"detail": "<string>"}`. Observed for 422, 404 and 409; 500 was not provoked, and its body comes from the source (`{"detail": "internal server error"}`). The client reads `detail` when it is a string and otherwise falls back to a status-based message. Suggested: declare the error body as `{detail: string}`.
- **Undeclared 404.** The job-status, export and `GET /api/events/{id}/strata` routes return 404 (and the exports 409) but declare only 200 and 422. The client reads the `detail` string. Suggested: declare them.
- **`Content-Disposition` is not exposed through CORS.** The export responses send it, but there is no `Access-Control-Expose-Headers`, so a cross-origin `fetch` can't read it. The client builds the same name itself (`strideopt-plan-{jobId}.csv` / `.ics`). Suggested: `expose_headers=["Content-Disposition"]` in the CORS middleware.

**The API and its schema agree, but differ from the spec** (declared in the OpenAPI, harmless, tolerated by the UI; the suggestion is to update the spec, no backend change)

- Extra fields: `baseline_finish_seconds`; `search_meta.eps_scale` and `retries`; `eps` (and its per-sport entries) may be null.
- `predicted_splits` is a map of the event's sports, not the fixed `{swim, t1, bike, t2, run}`.
- Segments carry `label`, and `duration_s` / `distance_m` instead of `duration` / `distance`.

**Informational**

- Job status values are `queued`, `running`, `done` and `failed`. The request body uses `goal_event_id`, `race_date` and `age_group`, and extra fields are rejected.
- The `error` shape of a `failed` job was not observed (it could not be provoked); the client relies on the schema.
