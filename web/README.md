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
| `npm run typecheck` | `tsc -b`. |
| `npm run lint` | ESLint (typescript-eslint strict, react-hooks, jsx-a11y). |
| `npm test` | Vitest unit, component and contract tests. |
| `npm run e2e` | Playwright against the mock, desktop (1280 px) and mobile (375 px). |
| `npm run e2e:real` | The same Playwright test against an already-running real API (desktop only). |
| `npm run api:snapshot` | Refresh `openapi.json` from a running API. |
| `npm run api:types` | Regenerate `src/api/schema.d.ts` from `openapi.json`. |
| `npm run mock:fixtures` | Regenerate the mock's sample plans in `src/mocks/`. |

The first time you run Playwright, install its browser with `npx playwright install chromium`.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` | API origin. A trailing slash is removed. |
| `VITE_USE_MOCK` | `true` in `.env.development` | `true` starts the mock API (MSW service worker) before the app renders and shows the demo banner. |

## Mock outcome triggers

The mock decides the outcome of a plan request from the seconds part of the goal time. The job takes about 6 s to finish.

| Goal time ends in | Result |
|---|---|
| `:01` | Done, but the goal is not reached (3 min over). |
| `:02` | The job fails with "mock: no feasible schedule". |
| `:03` | The request is rejected with 422 "goal_time_seconds: mock validation error". |
| anything else | Done, goal reached (2 min under). |

The mock always returns the same fixed block (2027-01-04 to 2027-04-25), re-anchored to the goal time you enter. Its events mirror a freshly built events fixture, in the same order and with the same fields, each with a synthetic field. By default it lists the four generic races, in order of race distance: `10k` ("10 km"), `half_marathon` ("Half marathon"), `marathon` ("Marathon") and `ironman_70_3` ("70.3 triathlon"). With `?all=true` it also lists the fixture's specific races (`synthetic-10k`, `synthetic-703`, `synthetic-half-marathon`, `synthetic-marathon`), as the API does.

The mock returns a sample plan of the kind the chosen race needs, decided by the race's sports: the 70.3 sample plan (swim, bike, run and bricks) for the 70.3 races, and a running-only plan for the 10 km, half marathon and marathon races. The running plans are one runner's (paces from a 50-minute 10 km) with each distance's volume, written for goals of 50:00, 1:50:00 and 4:00:00: their peak weeks are about 4.4, 5.5 and 7.1 h, with long runs of up to 80 min, 115 min and 3 h. Every sample plan has a 10 h ceiling, whatever was entered. In mock mode a banner on every page says the plans are fixed samples, not the optimiser's, and the plan view also labels each plan as a sample. Mock jobs live in the page, so reloading `/plans/:id` in mock mode shows "Plan not found"; reload-resume can only be shown against the real API.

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
- **Contract test:** validates the mock fixtures and every mock response against the schemas in `openapi.json`. If the snapshot is refreshed and the contract changes, the mock fails loudly.
- **End-to-end** (`npm run e2e`): one Playwright test of the full flow (onboarding, generating, plan, workout detail, both exports), run at 1280 px and 375 px. It runs axe on each screen and fails on serious or critical violations.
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
