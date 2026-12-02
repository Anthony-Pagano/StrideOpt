# M6 — React web UI

Part 1 is the design. Part 2, the implementation plan, is added below it once the owner approves Part 1.

---

# Part 1 — Design

## Intent

An athlete opens StrideOpt, answers a short onboarding (goal race and time, dates, the hours they have, who they are, a few benchmarks, recent training). They wait a few seconds to a minute while the backend searches, then see **one day-by-day plan for the whole block**: what to do and when, with absolute targets, and whether the plan reaches their goal. The plan reaches the goal with the least fatigue. If no plan reaches it, they see the closest plan and how far it misses.

This milestone is the browser front end for the M5 API (now merged into main). It must also run fully against a mock API, so it can be developed, demonstrated and tested without Python.

## The brief, in short

The owner's M6 brief isn't in the repo, so its binding parts are restated here.

**Product rules (owner decisions):**
- The user never reports fatigue.
- The UI shows what to do and when, with absolute targets, and never why.
- The weekly hours figure is a ceiling: show "uses X of Y hours".
- Say near the predicted time that predictions are approximate to a few minutes.
- Generation takes seconds to about a minute, so show a progress screen.

**Required pieces:**
- `web/src/api/types.ts`.
- `web/scripts/make_sample_plan.ts`, which writes `web/src/mocks/sample_plan.json` (16-week 70.3, `search_meta.mode: "mock"`) and `sample_plan_not_qualified.json` (`qualified: false`, `miss_seconds: 180`).
- MSW handlers for events, strata, POST plans and GET plan. Progress rises over about 5 s, and there are ways to trigger not-qualified and failed.
- Polling every 1 s while queued or running.
- A responsive layout down to 375 px; labelled inputs; keyboard navigation and focus management in the wizard; sufficient contrast; no `any`.

**Done when:**
- `npm run dev` runs the full flow against the mock.
- The qualified, not-qualified and failed states can be demonstrated.
- typecheck, lint, test and build pass, and the Playwright test passes against the mock.
- `web/README.md` covers setup, the env vars and the switch to the real API.
- §5.7 (the real-API integration) is done or explicitly deferred.
- The code has been reviewed and the branch presented without merging.

## Goals

- The full flow works with `npm run dev` against the mock: onboarding → generating → plan view → workout detail → exports. The same flow also works against the real API.
- The qualified, not-qualified, failed and validation-error states can all be demonstrated in the mock.
- Light weeks never look like bugs: every week says "uses X of Y h".
- Every API error shows a readable message. Nothing fails silently.
- Usable at 375 px wide, by keyboard alone, and with a screen reader.

## Non-goals

- No fatigue or how-you-feel input, and no explanation of why a workout was chosen (owner decisions).
- No accounts, no saved profiles, and no persistence across a page reload. Wizard state lives in memory only, as the brief says.
- No job cancellation on the server. Leaving the generating screen stops polling, but the job keeps running there; the API has no cancel endpoint.
- No changes outside `web/**` and this plan. Contract differences are reported to the owner, never fixed in `api/`.
- No reformatting of units in targets. Target strings are shown exactly as sent.

## Anti-goals (would be a failure even if it technically works)

- The progress bar drops back during an engine retry and looks broken.
- A plan with many rest days looks like a rendering bug.
- Sport is shown by colour alone.
- A date shows one day off because of a timezone.
- The mock plan could be mistaken for real engine output.
- The mock drifts from the real contract without anything failing.

## Constraints

- **Boundaries:** change only `web/**` and `docs/plans/m6-web-plan.md`. Never touch `engine/`, `api/`, `cli/`, `benchmarks/` or the root Python dependency files.
- **Stack (fixed by the brief):** Vite, React and TypeScript in strict mode with no `any`; React Router; TanStack Query; React Hook Form with zod; MSW; Vitest with React Testing Library; one Playwright end-to-end test.
- **Env:**
  - `VITE_API_BASE_URL`, default `http://localhost:8000`.
  - `VITE_USE_MOCK`, default `true` in dev.
- **Scripts that must pass:** `npm run typecheck`, `npm run lint`, `npm test`, `npm run build`, and the Playwright test.
- **Node 22.** Scripts in `web/scripts/` run with Node's built-in TypeScript type stripping, so they use erasable syntax only.
- **The real API's CORS** allows `http://localhost:5173`, which is Vite's default dev port.

## Approaches

The brief fixes the stack, so there is one sensible architecture: a client-side single-page app, server state in TanStack Query, and MSW intercepting `fetch` when mocked. Alternatives were not worth weighing; server rendering or a different state library would only add moving parts.

The one real choice was where the API types come from. **Owner decision O1:** M5 is merged, so generate them from the real API's OpenAPI schema at the start (`openapi-typescript`), rather than hand-writing `types.ts` from §6 and replacing it at the end.

## Owner decisions

| # | Decision |
|---|---|
| O1 | Generate the API types from the real OpenAPI schema now; keep the mock for development and tests. |
| O2 | Tailwind CSS, with no component library. |
| O3 | Sport colours from the colour-blind-safe Okabe–Ito palette: swim blue, bike orange, run green, brick purple, rest plain grey text. Every sport always shows an icon and a text label as well. |
| O4 | On mobile the plan defaults to a list; from tablet width (768 px) up it defaults to the calendar grid. Both have a toggle. |
| O5 | The display name is **StrideOpt**, with the subtitle "Endurance training optimiser". |

## The contract the UI builds against

- **Source of truth:** `web/openapi.json`, a committed snapshot of the merged M5 schema. `npm run api:types` generates `web/src/api/schema.d.ts` from it, and `web/src/api/types.ts` gives the generated shapes short names (`Profile`, `PlanResult`, `Day`, `Segment`, `JobStatus`, `EventSummary`, `Strata`). `npm run api:snapshot` refreshes the snapshot from a running API at `VITE_API_BASE_URL`.
- **Known differences from §6** (all additions; the UI tolerates them):
  - `baseline_finish_seconds` is an extra field.
  - `search_meta` has the extra fields `eps_scale` and `retries`, and `eps` may be null, as may its per-sport entries.
  - `predicted_splits` is a free-form map of name to seconds.
  - Segments carry `label`, `duration_s`, `distance_m`, `target` and `repeats`.
- **A known schema mismatch:** the OpenAPI document declares 422 bodies as a list of validation errors, but the API sends `{"detail": "<string>"}` for the errors observed (422, 404 and 409; 500 from the source only). The client reads `detail` as a string when it is one and otherwise falls back to a status-based message. This goes to the owner as a report; nothing in `api/` changes.
- **Request limits** that the forms mirror:
  - `goal_time_seconds` > 0.
  - `weekly_hours_ceiling` above 0 and at most 40.
  - Benchmarks > 0.
  - `recent_weekly_hours` ≥ 0, with all three keys always sent.
  - A bike benchmark needs FTP or 20-minute power, and a run benchmark needs a 5 km or 10 km time.
  - A swim benchmark needs both times, and the 400 m time must be at least twice the 200 m time (the engine's rule in `engine/optimiser/profile/schema.py`).
  - The block is 7–364 days, which is 1–52 weeks.
  - `gender` is `male` or `female`.
- **Out-of-scope sports:** their benchmark is sent as `null` and their recent hours as `0`.

## Screens and routes

| Route | Screen |
|---|---|
| `/` | Redirects to `/setup/goal`. |
| `/setup/:step` | Onboarding, with steps `goal`, `dates`, `hours`, `athlete`, `benchmarks`, `recent` and `review`. Opening a step whose earlier steps are incomplete redirects to the first incomplete one. |
| `/plans/:jobId` | Polls the job and shows the generating screen (queued or running), the failure screen (failed), or the plan view (done). Reloading resumes polling, because the job id is in the URL. |
| `/plans/:jobId/days/:date` | Workout detail, as a drawer over the plan view; it is deep-linkable. |
| anything else | "Page not found", with a link to start. |

### Onboarding

The wizard shows one step per screen, with Back and Next and "Step n of 7". The state lives in a React context above the router, so it survives step changes but not a reload.

- **Validation:** each step is its own React Hook Form form with a zod schema, and Next validates only that step. Back keeps what was typed without validating it.
- **Focus:** on every step change, focus moves to the step's heading. A failed Next focuses the first invalid field.
- **Errors:** each error message is linked to its input (`aria-describedby`, `aria-invalid`).
- **Keyboard:** Enter submits the step, which is the same as Next.

The steps:

1. **Goal:** the event, from `/api/events`, and the goal time typed as `h:mm:ss`. The event list shows loading and error states.
2. **Dates:** block start and race date (native date inputs). Show the length as "N weeks" (whole weeks, rounded down, with any leftover days, e.g. "15 weeks 6 days"). The race must be after the start; the block (race date minus start date) must be 7–364 days.
3. **Hours:** the weekly hours ceiling, between 0 and 40 in 0.5 h steps, with the hint "This is a ceiling. Your plan may use less."
4. **Athlete:** gender and age group, both from `/api/events/{id}/strata` for the chosen event. If the event changes later, earlier choices that are no longer offered are cleared.
5. **Benchmarks:** one section per sport in the event, each with an "I don't have this" toggle that sends `null`.
   - Bike: a choice of FTP or 20-minute power, then watts.
   - Run: a choice of 5 km or 10 km, then a time (`mm:ss` or `h:mm:ss`).
   - Swim: the 400 m time and the 200 m time, both `mm:ss`. The 400 m time must be at least twice the 200 m time, the same rule the API applies. The message reads "Your 400 m time must be at least twice your 200 m time."
   - At least one sport needs a benchmark.
6. **Recent:** recent weekly hours, one input for each sport in the event, each 0 or more.
7. **Review:** a summary with an Edit link per step, and **Generate plan**.
   - On 202 it navigates to `/plans/:jobId`.
   - On 422 it shows the API's `detail` above the button.
   - A network error shows a readable message, and nothing is lost.

### Generating

- **Progress bar:** an accessible `role="progressbar"` showing the percentage, with "Waiting to start…" while queued and "Generating your plan…" while running.
- **When progress drops:** if `progress` falls below the highest value seen so far, the label becomes "Refining the search…" and the bar follows the real value. The real engine retries up to twice, and the mock does it once.
- **Polling:** every 1 s while queued or running, and stops when the screen unmounts. A "Cancel" link returns to the review step; the job keeps running on the server and is never shown.
- **Failed:** show the API's `error` text and a **Try again** button.
  - If the wizard state is still in memory, Try again re-submits the same profile and goes to the new job.
  - If it isn't (after a reload), Try again goes to `/setup/goal`.
- **Unknown job (404):** "This plan doesn't exist or has expired", with a link to start over.
- **Polling network errors:** show a readable message; polling keeps retrying, and the message clears once polling succeeds.

### Plan view

**Header:**
- Qualified: "On track: predicted 6:58 vs goal 7:00".
- Not qualified: "No plan reaches 7:00. Closest: 7:03 (3 min over)."
- Below either: "Predictions are approximate, to within a few minutes."
- Times are `h:mm`, rounded to the nearest minute.
- When the miss is under a minute, use `h:mm:ss` and seconds, e.g. "Closest: 7:00:20 (20 s over)", so the two times never look identical.

**Splits:** swim, T1, bike, T2 and run in that order, showing only those present and then any unknown keys. Times are `h:mm:ss`.

**Calendar:** one row per calendar week, Monday to Sunday.
- **Week header:** "Week n · 18 Jan" and "uses 7.5 of 10 h", from `weekly_summary`. Each entry is matched to the week containing its `week_start`.
- **Edges:** cells before the block start or after the last day are empty. The race date gets a "Race day" cell when it falls in the last week.
- **Day cells:** a sport badge (colour plus icon plus label), the workout name and the duration ("45 min", "1 h 30 min").
- **Rest days:** quiet: grey "Rest" text, no badge fill, and not clickable.
- **Workout days:** a link to the day's detail.
- **List mode:** the same weeks, with one day per line.

**Exports:** "Download CSV" and "Download calendar (.ics)" buttons. They fetch the export endpoint and save the file, rather than being plain links, for two reasons. A 404/409/network failure then shows a readable message instead of a browser error page. And it works with the mock, which a plain cross-origin link wouldn't. The file name is `strideopt-plan-{jobId}.csv` / `.ics`, the same name the API sends. It is built on the client because the real API's CORS doesn't expose `Content-Disposition` to a cross-origin `fetch`; that goes in the owner report as a minor note.

**Model assumptions:** a collapsed `<details>` panel with a table of parameter, value, status and source. Non-scalar values are shown as compact JSON. Its label says it is for transparency about the model.

### Workout detail

- **Layout:** a native `<dialog>`, a right-hand drawer on wide screens and full screen on mobile. It gives focus trapping and Esc to close; closing returns to the plan and restores focus to the day that opened it.
- **Header:** the date, sport badge, workout name and total duration.
- **Segments:** one row per segment with the label, repeats ("5 ×" when more than 1), the duration from `duration_s` as `m:ss` or `h:mm:ss` or the distance from `distance_m` as "400 m", and the `target` string exactly as sent.

## Mock API

- **Handlers:** MSW handlers implement the same paths at `${VITE_API_BASE_URL}/api/...` with the same status codes and `{"detail": string}` errors.
  - In the browser they start before the app renders when `VITE_USE_MOCK=true`.
  - In Vitest a node MSW server uses the same handlers.
- **Events:** mirror the real synthetic fixture, so the same end-to-end test runs against both:
  - `synthetic-703` "Synthetic 70.3 (not a real race)" (`ironman_70_3`, location "Nowhere", sports swim, bike and run).
  - `synthetic-marathon` "Synthetic Marathon (not a real race)" (`marathon`, sports run).
- **Strata:** genders `["male", "female"]`; age groups `18-24`, `25-29`, `30-34`, `35-39`, `40-44`, `45-49`, `50-54`, `55-59`, `60-64`, `65-69` and `70+`. An unknown event id gives 404.
- **Jobs:** `POST /api/plans` stores the job in memory and returns 202 with a uuid. `GET /api/plans/{id}` derives the status from the time since creation:
  - queued for about 0.5 s;
  - running, rising to 0.6;
  - dropping once to 0.1 (a simulated retry);
  - rising to 1.0;
  - done at about 6 s.
- **Unknown jobs and early exports:** an unknown id gives 404, and an export before done gives 409.
- **Triggers:** chosen by the seconds part of the goal time (mock only, documented in the README):

  | Goal time ends in | Result |
  |---|---|
  | `:01` | done, not qualified (miss 180 s) |
  | `:02` | the job fails with "mock: no feasible schedule" |
  | `:03` | 422 `{"detail": "goal_time_seconds: mock validation error"}` |
  | anything else | done, qualified |

- **Results:** built from the fixtures, re-anchored to the request.
  - **Goal:** `goal_seconds` is set to the request's goal.
  - **Qualified result:** predicted = goal − 120 s.
  - **Not-qualified result:** predicted = goal + 180 s and `miss_seconds` = 180.
  - **Splits:** scaled so they sum to the predicted time.
  - **Days and weeks:** unchanged; the fixture block is fixed.
- **Exports:** the mock returns a small CSV and ICS built from the fixture days, with the right content types and `Content-Disposition`.
- **Fixtures:** `web/scripts/make_sample_plan.ts` deterministically writes `web/src/mocks/sample_plan.json` and `sample_plan_not_qualified.json`.
  - **Block:** the contract example's dates, 2027-01-04 (a Monday) to the day before race day 2027-04-25, i.e. 111 days.
  - **Content:** mostly 4–6 sessions a week, building, with a lighter final 1–2 weeks. All three sports and a few bricks appear.
  - **Targets:** realistic strings such as "250 W", "4:10/km", "1:45/100m" and "easy", with segment shapes like the real API's (Warm-up / main / Cool-down, and Recovery rows with target "easy").
  - **Weekly summary:** computed from the days, with ceiling 600.
  - **Provenance:** a few rows whose source says "mock".
  - **Search meta:** `mode: "mock"`.
- **Contract test:** a Vitest test validates both fixture files, and every mock handler's response, against the schemas in `web/openapi.json` (using Ajv). If the real contract changes and the snapshot is refreshed, the mock fails loudly.

## Errors

One `ApiError` type carries the status and a readable message, and every screen shows it in a visible alert region (`role="alert"`).

| Case | Message |
|---|---|
| A `{"detail": string}` body | The detail, as sent. |
| 404 job | "This plan doesn't exist or has expired." |
| 500 | "The server had a problem. Please try again." |
| A network failure | "Can't reach the StrideOpt API at {base URL}. Is it running?" |
| Anything else | "Unexpected response from the server (HTTP {status})." |

## Dates and times

Calendar dates (`YYYY-MM-DD`) are handled as plain dates, with no time zone. A small helper module parses, compares, adds days, finds the Monday of a week and formats ("Mon 18 Jan"), all on UTC components. Nothing does `new Date("YYYY-MM-DD")` arithmetic in local time. Display uses the `en-GB` day-month order.

## Testing

- **TDD for every component and hook** (Vitest, React Testing Library, user-event, jsdom, MSW node server).
- **Contract test,** as above.
- **One Playwright test** of the full flow against the mock, run in two projects: desktop (1280 px) and mobile (375 px). It goes through onboarding, generating, the plan, a workout's detail and both exports (it checks the download events). It also runs an axe accessibility check on each screen and fails on serious or critical violations, which includes contrast.
- **Real-API run:** the same test runs against the real API (`VITE_USE_MOCK=false`, with uvicorn and the synthetic events DB) as the last task, desktop only, with a longer timeout because real plans take about 20 s.
- **Lint:** ESLint flat config with typescript-eslint (strict, with `no-explicit-any` as an error), react-hooks and jsx-a11y.

## Running

| Command | What it does |
|---|---|
| `npm run dev` | App on 5173 against the mock (`.env.development` sets `VITE_USE_MOCK=true`). |
| `npm run dev:real` | App against the real API at `VITE_API_BASE_URL`. |
| `npm run e2e` | Playwright against the mock. |
| `npm run e2e:real` | Playwright against an already-running real API. |

`web/README.md` covers setup, the env vars, the mock triggers, switching to the real API (starting uvicorn with the synthetic events DB, from `api/README.md`), and refreshing the API types.

## Final integration (brief §5.7)

M5 is merged, so this is done, not deferred:
- refresh `web/openapi.json` from the running API, regenerate the types, and fix any mismatches in `web/`;
- run the Playwright test against the real API;
- report contract differences to the owner (at least the 422 schema mismatch above) without changing the backend.

## Claude's calls (the owner can override)

- Seconds-based mock triggers (`:01` / `:02` / `:03`). They keep the demo goal times realistic.
- **The mock re-anchors results to the requested goal,** so the header reads sensibly in demos.
- **Exports are fetch-and-save buttons, not plain links,** so errors are visible and the mock works.
- **`npm run dev` stays on the mock and `npm run dev:real` uses the real API.** The brief's "done when" requires `npm run dev` to run against the mock, and the mock runs without Python.
- **Mock events copy the real synthetic fixture's ids,** so one end-to-end test covers both backends.
- **Rounding:** `h:mm` rounded to the minute in the header, switching to seconds when the miss is under a minute.
- **Race day** is shown as a marker in the calendar.
- **Axe checks** in the end-to-end test, to cover "sufficient contrast" and other accessibility basics.
- **The date format** is `en-GB`, e.g. "Mon 18 Jan".
- **The mock and builds:** the mock is loaded with a dynamic import only when `VITE_USE_MOCK=true`, so a normal production build doesn't include it. A build made with `VITE_USE_MOCK=true` still runs the mock, because MSW's worker file is in `web/public/`. There's no deploy target. Playwright runs against the dev server.
- **The contract test and error bodies:** 404 and 409 error bodies and the export bodies aren't described in the OpenAPI document. They are checked against a local `{detail: string}` shape, and the known 422 mismatch is exempt.
- **Partial weeks:** the API gives a partial first or last week the full weekly ceiling. The UI shows whatever `weekly_summary` says.
- **The end-to-end test** picks values that exist in both the mock and the real synthetic fixture: event `synthetic-703`, male, 30-34.

## Left to the builder

Component file breakdown within the folders, exact Tailwind classes, icon artwork (simple inline SVGs, no icon library), the fixture generator's training logic beyond the shape described, and package versions (current stable releases, locked by `package-lock.json`).

---

# Part 2 — Implementation plan

# M6 React Web UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Vite/React/TypeScript app in `web/` that takes an athlete from onboarding through generation to a browsable full-block plan, running against an MSW mock of the M5 API and, at the end, against the real API.

**Architecture:**
- **Pages:** a client-side React app. Server state lives in TanStack Query hooks over one `fetch` wrapper, and the wizard state in a React context.
- **Types:** API types are generated from a committed snapshot of the M5 OpenAPI schema.
- **Mock:** MSW handlers mirror the API. Vitest's node server and the dev browser worker share them, and an Ajv contract test checks them against the snapshot.

**Tech Stack:**
- Vite, React, TypeScript 5.9.3 (strict), React Router, TanStack Query, React Hook Form, zod and Tailwind CSS.
- MSW for the mock; Vitest, React Testing Library, user-event and jsdom for unit tests; Playwright with `@axe-core/playwright` for end to end.
- openapi-typescript and Ajv for the contract.

**Spec:** Part 1 of this file (owner-approved), plus `docs/spec.md` §1, §2, §5.2 and §10.

## Global Constraints

- **Files:** only `web/**` and `docs/plans/m6-web-plan.md` may change. Never touch `engine/`, `api/`, `cli/`, `benchmarks/`, `pyproject.toml` or `uv.lock`. Running `uv run …` to read the API schema or to serve it is allowed.
- **TypeScript:** strict mode; no `any`, whether explicit, `as any` or `@ts-ignore`; `@typescript-eslint/no-explicit-any` is an error.
- **Pinned versions:** TypeScript exactly `5.9.3` (typescript-eslint needs a version below 6.1; openapi-typescript needs 5.x). Every other package is the current stable release, locked in `web/package-lock.json`.
- **Library APIs:** majors may be newer than you remember (React Router 8, MSW 3, Vitest 5, zod 4, Tailwind 4, Vite 8). Check each library's installed types and README in `node_modules` before using it, and don't write from memory.
- **API types:** they come only from `web/src/api/types.ts`, which re-exports names from the generated `web/src/api/schema.d.ts`. Never hand-write a response shape that the schema defines.
- **Env:**
  - `VITE_API_BASE_URL`, default `http://localhost:8000`, trailing slash stripped.
  - `VITE_USE_MOCK`: `true` in `web/.env.development`.
- **Every API error** surfaces as an `ApiError` with a readable message, shown in a `role="alert"` region. These exact strings come from Part 1 "Errors":
  - "This plan doesn't exist or has expired."
  - "The server had a problem. Please try again."
  - "Can't reach the StrideOpt API at {base}. Is it running?"
  - "Unexpected response from the server (HTTP {status})."
- **Exact display copy:**
  - "On track: predicted {p} vs goal {g}".
  - "No plan reaches {g}. Closest: {p} ({n} min over)."
  - "Predictions are approximate, to within a few minutes."
  - "uses {x} of {y} h".
  - "This is a ceiling. Your plan may use less."
  - "Refining the search…", "Waiting to start…" and "Generating your plan…".
  - "Your 400 m time must be at least twice your 200 m time."
  - Display name "StrideOpt", subtitle "Endurance training optimiser".
- **Sport colours (Okabe–Ito):**
  - swim `#0072B2`
  - bike `#E69F00`
  - run `#009E73`
  - brick `#CC79A7`
  - rest: plain grey text

  Sport is never shown by colour alone: there is always an icon and a text label. Text contrast is at least 4.5:1.
- **Dates:** calendar dates are `YYYY-MM-DD` strings, and all arithmetic goes through `web/src/lib/dates.ts`, on UTC components. Vitest runs with `TZ=America/Los_Angeles` so that local-time bugs show up.
- **Layout:** responsive down to 375 px, and the plan view's grid/list breakpoint is 768 px.
- **Commits** carry no Co-Authored-By trailer and do not mention Claude (owner rule).

## Review Focus

1. **Timezones:** a user west of UTC sees "Mon 4 Jan" for `2027-01-04`, never "Sun 3 Jan". This is pinned in Task 2 by tests run under `TZ=America/Los_Angeles`.
2. **Blocks that don't start on Monday:** a block starting on a Wednesday, or a race on a Monday, still lines up in Mon–Sun rows, with empty leading cells and the race marker in the right place. Pinned in Task 8 `buildWeeks` tests.
3. **Sparse plans:** a plan that is almost all rest (the real API gives 15 workouts in 111 days for the contract example) renders every week with "uses x of y h" and no blank or broken rows. Pinned in Task 8.
4. **Run-only events:** for the marathon, only run fields appear, and the request sends `bike: null`, `swim: null`, and `0` recent hours for both. Pinned in Task 6 `buildProfile` and step tests.
5. **Reloads mid-flow:** a reload on `/setup/benchmarks` redirects to the first incomplete step. A reload on a failed job makes "Try again" go to `/setup/goal`. Pinned in Tasks 5 and 7.

---

### Task 1: Scaffold, tooling and the API types

**Files:**
- Create the `web/` project:
  - `package.json`, `package-lock.json`, `index.html`, `vite.config.ts`, `vitest.config.ts` (or a `test` block in the Vite config), `tsconfig.json` and its referenced configs, `eslint.config.js`, `playwright.config.ts`
  - `.env.development`, `.gitignore`
  - `public/mockServiceWorker.js` (from `npx msw init public --save`)
  - `openapi.json`, `scripts/snapshot_openapi.ts`
  - `src/main.tsx`, `src/App.tsx`, `src/index.css`
  - `src/api/schema.d.ts` (generated), `src/api/types.ts`
  - `src/test/setup.ts`, `src/App.test.tsx`
- Root `.gitignore`: unchanged. `web/.gitignore` covers `node_modules`, `dist`, `test-results` and `playwright-report`.

**Interfaces:**
- **Produces the npm scripts:**

  | Script | Command |
  |---|---|
  | `dev` | `vite` |
  | `dev:real` | `VITE_USE_MOCK=false vite` |
  | `build` | `tsc -b && vite build` |
  | `typecheck` | `tsc -b` (configs use `noEmit`) |
  | `lint` | `eslint .` |
  | `test` | `vitest run` |
  | `e2e` | `playwright test` |
  | `e2e:real` | `E2E_REAL=1 playwright test --project=desktop` |
  | `api:types` | `openapi-typescript openapi.json -o src/api/schema.d.ts` |
  | `api:snapshot` | `node scripts/snapshot_openapi.ts` |
  | `mock:fixtures` | `node scripts/make_sample_plan.ts` (the script arrives in Task 3) |

- **Produces in `src/api/types.ts`:** named aliases of `components["schemas"][…]`:

  | Alias | Schema |
  |---|---|
  | `Profile` | `ProfileRequest` |
  | `PlanResult` | `PlanResultOut` |
  | `Day` | `DayOut` |
  | `Segment` | `SegmentOut` |
  | `JobStatus` | `JobStatusOut` |
  | `JobCreated` | `JobCreated` |
  | `EventSummary` | `EventOut` |
  | `Strata` | `StrataOut` |
  | `WeekSummary` | `WeekOut` |
  | `Provenance` | `ProvenanceOut` |

  Also `Sport = Day["sport"]`.
- **Produces `src/test/setup.ts`:** loads the jest-dom matchers, cleans up after each test, and stubs `window.matchMedia` (matches `false` unless a test overrides it). Task 3 adds the MSW server lifecycle here.
- **Vitest:** jsdom environment, `TZ=America/Los_Angeles` set before workers start (in the config file's top level or the script), and `e2e/**` excluded.
- **ESLint:** typescript-eslint `strictTypeChecked` (or `strict` if type-checked lint proves too slow, as long as `no-explicit-any` is an error), react-hooks, jsx-a11y, and ignores for `dist`, `src/api/schema.d.ts` and `public/mockServiceWorker.js`.
- **Tailwind:** v4 through its Vite plugin, with `@import "tailwindcss"` in `src/index.css`.

- [ ] **Step 1:** Create the project and install dependencies (TypeScript pinned to 5.9.3). Run `npx msw init public --save`.
- [ ] **Step 2:** Snapshot the merged API schema. From the repo root, run `uv run python -c "import json; from api.main import create_app; print(json.dumps(create_app().openapi(), indent=2))" > web/openapi.json`. Then run `npm run api:types` and write `src/api/types.ts`. `scripts/snapshot_openapi.ts` fetches `${VITE_API_BASE_URL or http://localhost:8000}/openapi.json` and writes `openapi.json` pretty-printed. It fails with a clear message if the API isn't reachable.
- [ ] **Step 3:** Write the failing test `src/App.test.tsx`:

  ```ts
  it("shows the app name and subtitle", () => {
    render(<App />);
    expect(screen.getByText("StrideOpt")).toBeInTheDocument();
    expect(screen.getByText("Endurance training optimiser")).toBeInTheDocument();
  });
  it("types.ts exposes the generated shapes", () => {
    expectTypeOf<Profile["gender"]>().toEqualTypeOf<"male" | "female">();
    expectTypeOf<Sport>().toEqualTypeOf<"swim" | "bike" | "run" | "brick" | "rest">();
  });
  ```

- [ ] **Step 4:** Run `npm test` and expect FAIL: `App` doesn't exist yet.
- [ ] **Step 5:** Write `App.tsx`: a header with the name and subtitle, and a `<main>`. Write `main.tsx`: if `import.meta.env.VITE_USE_MOCK === "true"`, it dynamically imports `./mocks/browser` and awaits `startMockWorker()` before rendering. That module arrives in Task 3, so for now guard it with a TODO-free stub, `src/mocks/browser.ts` exporting `startMockWorker = async () => {}`, which Task 3 replaces.
- [ ] **Step 6:** Run each of `npm test`, `npm run typecheck`, `npm run lint` and `npm run build`. All pass.
- [ ] **Step 7:** Commit with `git add web && git commit -m "feat(web): scaffold Vite React app with generated API types"`.

### Task 2: Dates, formatting and the API client

**Files:**
- Create `web/src/lib/dates.ts`, `web/src/lib/format.ts` and `web/src/api/client.ts`, with tests alongside each (`*.test.ts`).

**Interfaces:**
- **Produces in `lib/dates.ts`** (all on `YYYY-MM-DD` strings, using UTC components):
  - `isIsoDate(s: string): boolean`
  - `addDays(date: string, n: number): string`
  - `daysBetween(from: string, to: string): number` (to − from)
  - `weekdayIndex(date: string): number` (Monday = 0 … Sunday = 6)
  - `mondayOf(date: string): string`
  - `formatDay(date: string): string`, e.g. "Mon 4 Jan"
  - `formatShortDate(date: string): string`, e.g. "4 Jan"
- **Produces in `lib/format.ts`:**
  - `parseClock(text: string): number | null`: accepts `h:mm:ss`, `mm:ss` or `m:ss`, with minutes and seconds below 60 when not leading. Returns seconds, or null if the input is invalid or 0.
  - `formatClock(seconds: number): string`: `h:mm:ss`, rounded to the second.
  - `formatHeaderTime(seconds: number): string`: `h:mm`, rounded to the nearest minute.
  - `formatMinutes(min: number): string`: "45 min", "1 h 30 min", "2 h".
  - `formatSegmentDuration(seconds: number): string`: `m:ss` below an hour, `h:mm:ss` from an hour.
  - `formatHours(minutes: number): string`: hours with one decimal, dropping ".0".
- **Produces in `api/client.ts`:**
  - `apiBaseUrl(): string`
  - `class ApiError extends Error { readonly status: number | null }`
  - `apiFetch<T>(path: string, init?: RequestInit & { notFoundMessage?: string }): Promise<T>`, which sends and accepts JSON
  - `downloadExport(jobId: string, kind: "csv" | "ics"): Promise<void>`

  The message rules come from Part 1 "Errors". The `{detail: string}` rule wins, except that `notFoundMessage` overrides on a 404.

- [ ] **Step 1:** Write the failing tests:

  ```ts
  // dates.test.ts (runs under TZ=America/Los_Angeles)
  expect(formatDay("2027-01-04")).toBe("Mon 4 Jan");
  expect(addDays("2027-02-28", 1)).toBe("2027-03-01");
  expect(addDays("2028-02-28", 1)).toBe("2028-02-29");
  expect(daysBetween("2027-01-04", "2027-04-25")).toBe(111);
  expect(mondayOf("2027-01-06")).toBe("2027-01-04");
  expect(mondayOf("2027-01-04")).toBe("2027-01-04");
  expect(weekdayIndex("2027-01-10")).toBe(6);
  expect(isIsoDate("2027-02-30")).toBe(false);

  // format.test.ts
  expect(parseClock("7:00:00")).toBe(25200);
  expect(parseClock("21:00")).toBe(1260);
  expect(parseClock("7:60:00")).toBeNull();
  expect(parseClock("abc")).toBeNull();
  expect(parseClock("0:00")).toBeNull();
  expect(formatHeaderTime(25080)).toBe("6:58");
  expect(formatHeaderTime(25229)).toBe("7:00");
  expect(formatClock(25220)).toBe("7:00:20");
  expect(formatMinutes(45)).toBe("45 min");
  expect(formatMinutes(90)).toBe("1 h 30 min");
  expect(formatMinutes(120)).toBe("2 h");
  expect(formatSegmentDuration(240)).toBe("4:00");
  expect(formatSegmentDuration(3900)).toBe("1:05:00");
  expect(formatHours(450)).toBe("7.5");
  expect(formatHours(600)).toBe("10");

  // client.test.ts: stub global fetch with vi.fn
  it("returns parsed JSON on 200");
  it("uses a string detail as the message");               // 422 {"detail":"weekly_hours_ceiling: …"}
  it("uses notFoundMessage on 404");                       // "This plan doesn't exist or has expired."
  it("maps 500 to the server-problem message");            // even when detail is "internal server error"
  it("maps a fetch rejection to the can't-reach message"); // status null, message names the base URL
  it("maps a non-JSON or detail-less error to the HTTP n message");
  it("downloadExport saves strideopt-plan-{id}.csv");      // asserts an <a download> was clicked with that name
  it("downloadExport surfaces 409 detail as ApiError");
  ```

- [ ] **Step 2:** Run `npm test` and expect FAIL: the modules are missing.
- [ ] **Step 3:** Implement the three modules to the signatures above. `downloadExport` fetches the blob, calls `URL.createObjectURL`, clicks a temporary `<a download>`, then revokes the URL. The tests stub `createObjectURL` and `revokeObjectURL`.
- [ ] **Step 4:** Run `npm test`, `npm run typecheck` and `npm run lint`. All pass.
- [ ] **Step 5:** Commit with `feat(web): date and time helpers and the API client`.

### Task 3: Mock fixtures, MSW handlers and the contract test

**Files:**
- Create:
  - `web/scripts/make_sample_plan.ts`
  - `web/src/mocks/sample_plan.json` and `sample_plan_not_qualified.json` (generated, committed)
  - `web/src/mocks/data.ts`, `timeline.ts` and `handlers.ts`
  - `web/src/mocks/browser.ts` (replaces the stub) and `server.ts`
  - Tests: `web/src/mocks/fixtures.test.ts`, `handlers.test.ts` and `contract.test.ts`
- Modify `web/src/test/setup.ts` to run the MSW node server: `beforeAll` listen with `onUnhandledRequest: "error"`, `afterEach` reset handlers, `afterAll` close.

**Interfaces:**
- **Consumes:** `types.ts`, `lib/dates.ts` and `apiBaseUrl()`.
- **Produces in `data.ts`:**
  - `MOCK_EVENTS: EventSummary[]`: the two synthetic events, exactly as in Part 1 "Mock API".
  - `MOCK_STRATA: Strata`
- **Produces in `timeline.ts`:**
  - `mockTimeline(elapsedMs: number): { status: JobStatus["status"]; progress: number }`, following the Part 1 timeline:
    - below 500 ms: queued at 0;
    - 500–2500 ms: running, linear from 0 to 0.6;
    - 2500–3000 ms: running at 0.1;
    - 3000–6000 ms: running, linear from 0.1 to 1.0;
    - from 6000 ms: done at 1.
  - `type MockOutcome = "qualified" | "not_qualified" | "failed" | "invalid"`
  - `mockOutcome(goalSeconds: number): MockOutcome`, keyed on `goalSeconds % 60`: 1 gives not_qualified, 2 failed, 3 invalid, anything else qualified.
  - `anchorResult(fixture: PlanResult, goalSeconds: number, outcome: "qualified" | "not_qualified"): PlanResult`: the predicted time is goal − 120 when qualified, or goal + 180 with `miss_seconds` 180 when not. Splits are scaled so they sum to the predicted time, with rounding error absorbed by the run split.
- **Produces in `handlers.ts`:** `createHandlers(opts: { baseUrl: string; now?: () => number }): RequestHandler[]`. The in-memory job map lives inside the closure.
- **Produces:**
  - `browser.ts`: `startMockWorker(): Promise<void>`, which starts with `onUnhandledRequest: "bypass"`.
  - `server.ts`: `mockServer`, the node server built from `createHandlers({ baseUrl: apiBaseUrl() })`.
- **The fixture script** must be deterministic, using a seeded PRNG or a fixed pattern, with no `Math.random`. It writes both JSON files, each a complete `PlanResult` with every required field:
  - **Block:** 111 days from `2027-01-04`, so the race is 2027-04-25.
  - **Weeks:** 4–6 non-rest days in most full weeks, peak minutes in the middle weeks, and the final two weeks lighter than the peak.
  - **Sports:** at least one swim, bike, run and brick.
  - **Segments:** shaped like the real API's: "Warm-up", main, "Cool-down", plus "Recovery" rows with target "easy". Bricks have "Bike"/"Run" rows. Targets look like "250 W", "4:10/km", "1:45/100m" or "easy".
  - **Weekly summary:** sums of `duration_min` per Mon–Sun week, with `ceiling_minutes` 600.
  - **Provenance:** 3–5 rows whose source contains "mock".
  - **Search meta:** `{ mode: "mock", eps: null, eps_scale: null, retries: 0, layers: 111, max_labels: 0, runtime_s: 0 }`.
  - **The qualified file:** goal 25200, predicted 25080.
  - **The not-qualified file:** `qualified: false`, goal 25200, predicted 25380, `miss_seconds: 180`.

- [ ] **Step 1:** Write the failing tests.

  **`fixtures.test.ts`:**
  - 111 days, consecutive from 2027-01-04.
  - `search_meta.mode === "mock"`.
  - Every sport plus a brick appears.
  - Most full weeks (at least 12 of 15) have 4–6 sessions.
  - The minutes of the last two weeks are each below the peak week's.
  - `weekly_summary` matches the day sums.
  - The not-qualified file has `qualified === false`, `miss_seconds === 180` and predicted − goal = 180.

  **`contract.test.ts`:**
  - Compile `openapi.json` `components.schemas` with Ajv (`strict: false`, `ajv-formats` for `date`).
  - Both fixtures validate as `PlanResultOut`.
  - `GET /api/events` validates as an array of `EventOut`.
  - The strata response validates as `StrataOut`.
  - `POST /api/plans` gives 202 and validates as `JobCreated`.
  - `GET` of the job, at several elapsed times, validates as `JobStatusOut`, including the done one with a `result`.
  - The 404, 409 and 422 bodies match `{detail: string}`.

  **`handlers.test.ts`** (with `now` injected):
  ```ts
  expect(mockTimeline(0)).toEqual({ status: "queued", progress: 0 });
  expect(mockTimeline(2400).progress).toBeGreaterThan(mockTimeline(2700).progress); // the simulated retry drop
  expect(mockTimeline(6000)).toEqual({ status: "done", progress: 1 });
  expect(mockOutcome(25201)).toBe("not_qualified");
  expect(mockOutcome(25202)).toBe("failed");
  expect(mockOutcome(25203)).toBe("invalid");
  expect(mockOutcome(25200)).toBe("qualified");
  it("anchorResult keeps splits summing to the predicted time");
  it("POST with goal :03 returns 422 detail 'goal_time_seconds: mock validation error'");
  it("a :02 job ends failed with error 'mock: no feasible schedule' and result null");
  it("unknown job → 404 {detail}");
  it("export before done → 409; after done → 200 text/csv and text/calendar");
  it("strata for an unknown event → 404");
  ```
- [ ] **Step 2:** Run `npm test` and expect FAIL.
- [ ] **Step 3:** Implement the script, run `npm run mock:fixtures` to write the JSON files, then implement `data.ts`, `timeline.ts`, `handlers.ts`, `browser.ts` and `server.ts`, and wire the node server into `setup.ts`. JSON imports are typed with `as PlanResult` only after the contract test proves the shape; put a one-line comment saying so.
- [ ] **Step 4:** Run `npm test`, `npm run typecheck` and `npm run lint`. All pass. Run `npm run dev` and check that `GET http://localhost:8000/api/events` from the browser console returns the mock events. Stop the server.
- [ ] **Step 5:** Commit with `feat(web): mock API with sample plans and a contract test`.

### Task 4: Query hooks, providers and routes

**Files:**
- Create:
  - `web/src/api/queries.ts` and `queries.test.tsx`
  - `web/src/app/routes.tsx`, `providers.tsx` and `NotFound.tsx`
  - `web/src/ui/ErrorAlert.tsx`
  - `web/src/test/render.tsx`
- Modify `web/src/App.tsx` to use the router and providers.

**Interfaces:**
- **Consumes:** `apiFetch`, `ApiError` and the types.
- **Produces in `queries.ts`:**
  - `createQueryClient(): QueryClient`: no retry on `ApiError` with status 400–499; up to 2 retries otherwise.
  - `useEvents()`: `GET /api/events`.
  - `useStrata(eventId: string | undefined)`: disabled until an id is given.
  - `useCreatePlan()`: a mutation of `Profile` to `JobCreated`.
  - `usePlanJob(jobId: string)`: query key `["plan", jobId]`, with `notFoundMessage` "This plan doesn't exist or has expired."
    - `refetchInterval` is 1000 while there is no data yet, or while the last status is queued or running.
    - It stops once the status is done or failed, or the error is a 404.
    - A network error doesn't stop it.
- **Produces in `providers.tsx`:** `AppProviders({ children, queryClient? })`, which wraps `QueryClientProvider` and `WizardProvider`. Task 5 creates `WizardProvider`; until then `AppProviders` renders only the query provider, and Task 5 adds the wizard.
- **Produces in `routes.tsx`:** `AppRoutes`, with the routes in Part 1's table. The screens are placeholders, each a heading with the route name, until later tasks replace them. `/` redirects to `/setup/goal`, and unknown paths render `NotFound` ("Page not found", with a link to `/setup/goal`).
- **Produces in `test/render.tsx`:** `renderApp(route: string)`. It uses a memory router at `route`, a fresh `createQueryClient()` with retries off, and `AppProviders`, and returns RTL's result plus `user` (a `userEvent.setup()` instance). Task 5 adds a second parameter, `opts?: { wizard?: Partial<WizardData> }`, which seeds `WizardProvider`.
- **Produces in `ErrorAlert.tsx`:** `ErrorAlert({ error }: { error: unknown })`: a `role="alert"` region showing `error.message` for an `ApiError`, or "Something went wrong." otherwise.

- [ ] **Step 1:** Write the failing tests in `queries.test.tsx`, using `renderHook` with providers and the MSW server:
  ```ts
  it("useEvents returns the mock events");
  it("useStrata stays idle without an id");
  it("usePlanJob polls until done");                                    // fake timers or a short real wait; asserts status sequence ends "done"
  it("usePlanJob stops polling on 404 and exposes the plan-not-found message");
  it("usePlanJob keeps polling after a network error");                 // server.use(http.get(…, () => HttpResponse.error())) once, then normal
  it("useCreatePlan surfaces a 422 detail as ApiError.message");
  ```
  In `routes.test.tsx`:
  - `/` lands on the goal step.
  - `/nope` shows "Page not found".
- [ ] **Step 2:** Run them and expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `npm test`, `npm run typecheck` and `npm run lint`. All pass.
- [ ] **Step 5:** Commit with `feat(web): query hooks, providers and routes`.

### Task 5: Wizard state, layout and steps 1–4

**Files:**
- Create:
  - `web/src/onboarding/state.tsx`, `schemas.ts` and `WizardLayout.tsx`
  - `web/src/onboarding/steps/GoalStep.tsx`, `DatesStep.tsx`, `HoursStep.tsx` and `AthleteStep.tsx`
  - `web/src/onboarding/SetupRoute.tsx`, which picks the step from `:step` and applies the redirect guard
  - Tests alongside each.
- Modify `providers.tsx` to add `WizardProvider` (`AppProviders` gains `wizard?: Partial<WizardData>`), `routes.tsx` to use `SetupRoute`, and `test/render.tsx` to accept `opts.wizard`.

**Interfaces:**
- **Produces in `state.tsx`:**
  - `STEPS = ["goal","dates","hours","athlete","benchmarks","recent","review"] as const`, and `type StepId = typeof STEPS[number]`.
  - The step types:
    - `GoalData { eventId: string; goalSeconds: number }`
    - `DatesData { start: string; race: string }`
    - `HoursData { ceiling: number }`
    - `AthleteData { gender: "male" | "female"; ageGroup: string }`
  - `WizardData = { goal?: GoalData; dates?: DatesData; hours?: HoursData; athlete?: AthleteData; benchmarks?: BenchmarksData; recent?: RecentData }`. Task 6 defines `BenchmarksData` and `RecentData` in `state.tsx`; declare them here as placeholder types that Task 6 completes.
  - `WizardProvider({ initial?: Partial<WizardData>, children })`.
  - `useWizard(): { data: WizardData; save<K extends keyof WizardData>(key: K, value: NonNullable<WizardData[K]>): void; reset(): void }`.
  - `firstIncompleteStep(data: WizardData): StepId`, which returns `"review"` when everything is filled.
  - **Rule:** saving a `goal` with a different `eventId` clears `athlete`, `benchmarks` and `recent`.
- **Produces in `schemas.ts`:**
  - `goalFormSchema`: `{ eventId: non-empty, goalTime: string }`. The goal time is refined to `parseClock() !== null`, with the message "Enter a time as h:mm:ss, e.g. 7:00:00".
  - `datesFormSchema`: `{ start, race }`, which must be valid ISO dates.
    - Race after start, or "The race must be after the block start".
    - 7–364 days, or "The block must be between 1 and 52 weeks".
  - `hoursFormSchema`: `{ ceiling: number > 0 and ≤ 40 }`, with the messages "Enter more than 0 hours" and "At most 40 hours a week".
  - `athleteFormSchema`: `{ gender: "male" | "female", ageGroup: non-empty }`.
- **Produces in `WizardLayout.tsx`:** `WizardLayout({ step, title, children, onBack?, nextLabel = "Next", formId })`.
  - It shows "Step n of 7" and an `<h1 tabIndex={-1}>` that receives focus on mount and whenever `step` changes.
  - Back is a button that calls `onBack`; Next is a submit button bound to `formId`.
- **Each step:** a React Hook Form form (`id={formId}`, using the zod resolver) pre-filled from the wizard data. Submitting it saves and navigates to the next step; Back navigates to the previous one without validating, but saves the current raw values when they pass validation.
  - **Dates step:** shows the live length "N weeks" or "N weeks D days" (from `daysBetween`).
  - **Hours step:** shows the ceiling hint.
  - **Athlete step:** loads strata for `goal.eventId`, showing a loading message and an `ErrorAlert` on error.
  - **Goal step:** the event select shows loading and an `ErrorAlert` when `/api/events` fails.

- [ ] **Step 1:** Write the failing tests:
  ```ts
  it("goal step lists events and saves eventId + goal seconds, then moves to dates"); // type 7:00:00 → wizard.goal.goalSeconds === 25200
  it("goal step shows the time-format error and focuses the field on bad input");
  it("goal step shows a readable alert when /api/events fails");    // server.use(… HttpResponse.error())
  it("dates step shows '15 weeks 6 days' for 2027-01-04 → 2027-04-25"); // 111 days
  it("dates step rejects a 400-day block with the 1–52 weeks message");
  it("hours step rejects 41 with 'At most 40 hours a week' and shows the ceiling hint");
  it("athlete step offers strata from the chosen event");
  it("Back returns to the previous step with values kept");
  it("focus moves to the step heading on each step change");
  it("opening /setup/benchmarks with only goal filled redirects to /setup/dates");
  it("changing the event clears athlete, benchmarks and recent");    // unit test of the reducer/save
  ```
- [ ] **Step 2:** Run them and expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `npm test`, `npm run typecheck` and `npm run lint`. All pass.
- [ ] **Step 5:** Commit with `feat(web): onboarding wizard steps 1-4`.

### Task 6: Benchmarks, recent hours, review and submit

**Files:**
- Create:
  - `web/src/onboarding/steps/BenchmarksStep.tsx`, `RecentStep.tsx` and `ReviewStep.tsx`
  - `web/src/onboarding/profile.ts`
  - Tests alongside each.
- Modify `state.tsx` (to complete the types), `schemas.ts` and `SetupRoute.tsx`.

**Interfaces:**
- **Produces in `state.tsx`:**
  - `type InScopeSport = "swim" | "bike" | "run"`
  - `BikeData = { kind: "ftp" | "twenty_min"; watts: number } | null`
  - `RunData = { kind: "5k" | "10k"; seconds: number } | null`
  - `SwimData = { t400: number; t200: number } | null`
  - `BenchmarksData = { bike?: BikeData; run?: RunData; swim?: SwimData }`. A key is present only for a sport in the event; `null` means "I don't have this".
  - `RecentData = Partial<Record<InScopeSport, number>>`
- **Produces in `schemas.ts`:**
  - `benchmarksFormSchema(sports: InScopeSport[])`: one section per sport, each with a `missing: boolean` toggle.
    - Bike: `kind` and `watts` > 0.
    - Run: `kind` and `time`, parsed by `parseClock`.
    - Swim: `t400` and `t200`, both parsed by `parseClock`, refined so that t400 ≥ 2 × t200, with the message "Your 400 m time must be at least twice your 200 m time."
    - The whole form needs at least one sport not missing: "Enter at least one benchmark".
  - `recentFormSchema(sports)`: each value ≥ 0, with the message "Enter 0 or more hours".
- **Produces in `profile.ts`:** `buildProfile(data: Required<WizardData>): Profile`.
  - Sports not in `data.benchmarks` become `null`.
  - Bike becomes `{ ftp_watts, twenty_min_power_watts }` with the unchosen field `null`.
  - Run becomes `{ five_k_seconds, ten_k_seconds }` with the unchosen field `null`.
  - Swim becomes `{ css_400_seconds, css_200_seconds }`.
  - `recent_weekly_hours` always has all three keys, with 0 for sports not in the event.
  - `gender` passes through, and the dates are the ISO strings.
- **Review:** shows each step's values with an "Edit" link to that step, and a **Generate plan** button that calls `useCreatePlan`.
  - On success it navigates to `/plans/{job_id}`.
  - On error it shows `ErrorAlert` above the button, keeps the data, and moves focus to the alert.
  - The button is disabled while submitting, with the label "Generating…".
- **Which sports are in the event:** the selected event's `sports` from `useEvents()`, filtered to swim, bike and run.

- [ ] **Step 1:** Write the failing tests:
  ```ts
  // profile.test.ts
  it("70.3 full profile maps to the §6 example body");   // assert deep-equal to the Part 1/§6 example JSON (event id synthetic-703)
  it("run-only event sends bike: null, swim: null and 0 recent hours for both");
  it("'I don't have this' on bike sends bike: null");
  it("20-minute power sends ftp_watts: null");
  // steps
  it("benchmarks step shows only the sports in the event");       // marathon → no Bike/Swim fieldsets
  it("rejects t400 < 2×t200 with the exact message");
  it("requires at least one benchmark");
  it("recent step shows one input per sport in the event");
  it("review → Generate posts the profile and navigates to /plans/<id>");
  it("review shows the 422 detail (goal :03 trigger) and keeps the data");
  it("review shows the can't-reach message when the API is down");
  ```
- [ ] **Step 2:** Run them and expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `npm test`, `npm run typecheck` and `npm run lint`. All pass.
- [ ] **Step 5:** Commit with `feat(web): benchmarks, recent hours, review and submit`.

### Task 7: The plan job route: generating, failed and not found

**Files:**
- Create `web/src/generating/PlanJobRoute.tsx`, `GeneratingScreen.tsx` and `FailedScreen.tsx`, with tests.
- Modify `routes.tsx`.

**Interfaces:**
- **Consumes:** `usePlanJob`, `useCreatePlan`, `useWizard`, `buildProfile` and `firstIncompleteStep`.
- **Produces `PlanJobRoute`**, which reads `:jobId` and renders by state:
  - loading → "Loading plan…";
  - a 404 → `ErrorAlert` plus a "Start over" link to `/setup/goal`;
  - any other error with no data → `ErrorAlert` (polling continues);
  - queued or running → `GeneratingScreen`;
  - failed → `FailedScreen`;
  - done → `PlanView`. Task 8 creates `PlanView`; until then it's a placeholder `<h1>Your plan</h1>`.
  - When data exists alongside an error, it renders by data and shows the `ErrorAlert` above.
  - It renders an `<Outlet />` for the day-detail child route.
- **Produces `GeneratingScreen({ status, progress })`:**
  - a `role="progressbar"` with `aria-valuemin` 0, `aria-valuemax` 100 and `aria-valuenow` = round(progress × 100), plus the visible percentage;
  - the label "Waiting to start…" while queued, "Generating your plan…" while running, or "Refining the search…" once progress has dropped below the maximum seen (tracked in a ref);
  - a "Cancel" link to `/setup/review`.
- **Produces `FailedScreen({ error })`:** shows the API's `error` text and a **Try again** button.
  - If `firstIncompleteStep(wizard.data) === "review"`, it re-posts `buildProfile(data)` and navigates to the new job.
  - Otherwise it navigates to `/setup/goal`.
  - A failed re-post shows an `ErrorAlert`.

- [ ] **Step 1:** Write the failing tests:
  ```ts
  it("shows queued then running progress, then the plan heading when done"); // real mock timeline via MSW, or a now() injected handler set
  it("progressbar aria-valuenow follows progress");
  it("label switches to 'Refining the search…' after progress drops");       // render with progress 0.6 then rerender 0.1
  it("failed job shows the error and Try again re-posts and navigates");      // wizard initial = complete data; goal :02
  it("Try again without wizard data goes to /setup/goal");                    // the reload case
  it("unknown job shows 'This plan doesn't exist or has expired.' and Start over");
  ```
- [ ] **Step 2:** Run them and expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `npm test`, `npm run typecheck` and `npm run lint`. All pass.
- [ ] **Step 5:** Commit with `feat(web): generating, failed and not-found screens`.

### Task 8: The plan view: header, splits, calendar and list

**Files:**
- Create:
  - `web/src/plan/outcome.ts`, `weeks.ts` and `PlanView.tsx`
  - `web/src/plan/PlanHeader.tsx`, `Splits.tsx`, `PlanCalendar.tsx`, `PlanList.tsx`, `DayCell.tsx` and `ViewToggle.tsx`
  - `web/src/ui/SportBadge.tsx` and `sports.ts`
  - `web/src/lib/useMediaQuery.ts`
  - Tests.
- Modify `PlanJobRoute.tsx` to render `PlanView`.

**Interfaces:**
- **Produces in `outcome.ts`:** `headline(result: PlanResult): { text: string; qualified: boolean }`, following the Part 1 header rules exactly. Times come from `formatHeaderTime`, and when `0 < miss_seconds < 60` from `formatClock` with "(n s over)".
- **Produces in `weeks.ts`:**
  - `type Cell = { kind: "empty"; date: string } | { kind: "day"; day: Day } | { kind: "race"; date: string }`
  - `type Week = { index: number; monday: string; cells: Cell[]; summary: WeekSummary | null }`, where `cells.length === 7`.
  - `buildWeeks(days: Day[], summaries: WeekSummary[]): Week[]`
    - The race date is the last day + 1.
    - Weeks run from `mondayOf(first)` to the week containing the race date.
    - A cell before the first day is `empty`; a cell on the race date is `race`; one after it is `empty`.
    - Each summary is matched by `mondayOf(week_start)`.
- **Produces in `sports.ts`:** `SPORTS: Record<Sport, { label: string; color: string | null; icon: (props) => JSX.Element }>`, with labels Swim, Bike, Run, Brick and Rest. Rest has `color: null`.
- **Produces `SportBadge({ sport })`:** an icon plus a visible label. The colour comes from `SPORTS`, and the text keeps 4.5:1 contrast.
- **Produces `PlanView({ jobId, result })`:** the header, the "Predictions are approximate…" note, the splits, the view toggle (default from `useMediaQuery("(min-width: 768px)")`: grid when it matches, list otherwise), and the calendar or list. Task 9 adds the export buttons and the assumptions panel to `PlanView`; leave clearly named slots for them.
- **Week header:** "Week {n} · {formatShortDate(monday)}", and "uses {formatHours(minutes_used)} of {formatHours(ceiling_minutes)} h" when there is a summary.
- **`DayCell`:**
  - A workout day is a `<Link to="days/{date}">` with the badge, the name and `formatMinutes(duration_min)`.
  - A rest day is grey "Rest" text, not a link.
  - A race cell shows "Race day".
- **`Splits`:** the order is swim, t1, bike, t2, run, then any other keys. The labels are "Swim", "T1", "Bike", "T2" and "Run", or the raw key for anything else. Times come from `formatClock`.

- [ ] **Step 1:** Write the failing tests:
  ```ts
  // outcome.test.ts
  expect(headline({...q, goal_seconds: 25200, predicted_finish_seconds: 25080}).text).toBe("On track: predicted 6:58 vs goal 7:00");
  expect(headline({...nq, goal_seconds: 25200, predicted_finish_seconds: 25380, miss_seconds: 180}).text).toBe("No plan reaches 7:00. Closest: 7:03 (3 min over).");
  expect(headline({...nq, goal_seconds: 25200, predicted_finish_seconds: 25220, miss_seconds: 20}).text).toBe("No plan reaches 7:00. Closest: 7:00:20 (20 s over).");
  // weeks.test.ts
  it("a block starting on Wednesday has two empty leading cells");
  it("the race date (last day + 1) is a race cell in the right column");
  it("a race on a Monday adds a final week whose first cell is the race");
  it("summaries are matched by the Monday of week_start");
  it("sample_plan: 16 weeks, 7 cells each");
  // components
  it("PlanView shows the header, the approximate note and the splits in race order");
  it("every week shows 'uses x of y h' even when nearly all rest");   // build a 111-day plan with one workout
  it("rest days are not links; workout days link to days/<date>");
  it("each sport shows its text label, not only a colour");
  it("default view is list on narrow screens and grid at ≥768px; the toggle switches");
  ```
- [ ] **Step 2:** Run them and expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `npm test`, `npm run typecheck` and `npm run lint`. All pass.
- [ ] **Step 5:** Commit with `feat(web): plan view with header, splits, calendar and list`.

### Task 9: Workout detail, exports and model assumptions

**Files:**
- Create `web/src/plan/WorkoutDetail.tsx`, `ExportButtons.tsx` and `ModelAssumptions.tsx`, with tests.
- Modify `routes.tsx` (the child route `days/:date` under `/plans/:jobId`) and `PlanView.tsx`.

**Interfaces:**
- **Consumes:** `usePlanJob(jobId)` (cached), `downloadExport`, `SportBadge`, `formatSegmentDuration`, `formatMinutes` and `formatDay`.
- **Produces `WorkoutDetail`:** reads `:jobId` and `:date` and finds the day.
  - It renders a native `<dialog>`, opened with `showModal()` in an effect and labelled by its heading. In jsdom, which lacks `showModal`, a test stub sets `open`.
  - Contents:
    - the heading (the workout name), `formatDay(date)`, the sport badge and the total duration;
    - a segment table with Segment, Repeats ("5 ×" when more than 1, otherwise empty), Duration/Distance (`formatSegmentDuration(duration_s)`, or `${distance_m} m`) and Target (the `target` string verbatim);
    - a close button.
  - Esc or close navigates to `..` and returns focus to the day link that opened it (find it by `href`).
  - If the date has no workout (unknown, or a rest day), it shows "No workout on this day." with the close button.
- **Produces `ExportButtons({ jobId })`:** two buttons, "Download CSV" and "Download calendar (.ics)". Each calls `downloadExport` and shows an `ErrorAlert` on failure, and is disabled while its download runs.
- **Produces `ModelAssumptions({ rows })`:** a `<details>` with the summary "Model assumptions" and the note "For transparency about the model; not needed to follow your plan." Its table has Parameter, Value, Status and Source columns. A value that is an object or array is shown as `JSON.stringify(value)`.

- [ ] **Step 1:** Write the failing tests:
  ```ts
  it("clicking a workout opens the dialog with segments as sent");          // target "4:10/km" text appears verbatim; "5 ×" shown
  it("distance segments show '400 m'");
  it("closing returns to the plan and focuses the opening day link");
  it("deep link /plans/<id>/days/<date> opens the detail over the plan");
  it("rest-day deep link shows 'No workout on this day.'");
  it("Download CSV calls the export endpoint and saves strideopt-plan-<id>.csv");
  it("an export error shows a readable alert");                             // server.use(409)
  it("Model assumptions is collapsed by default and lists every provenance row");
  ```
- [ ] **Step 2:** Run them and expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `npm test`, `npm run typecheck` and `npm run lint`. All pass.
- [ ] **Step 5:** Commit with `feat(web): workout detail, exports and model assumptions`.

### Task 10: The end-to-end test and the README

**Files:**
- Create `web/e2e/flow.spec.ts` and `web/README.md`.
- Modify `web/playwright.config.ts`.

**Interfaces:**
- **Playwright config:**
  - Projects: `desktop` (1280×800) and `mobile` (375×812).
  - `baseURL` is `http://localhost:5173`.
  - `webServer` runs `npm run dev -- --port 5173 --strictPort`, with env `VITE_USE_MOCK=true` normally or `VITE_USE_MOCK=false` when `E2E_REAL=1`.
  - The timeout is 60 s, or 180 s when `E2E_REAL=1`.
  - Browsers: if the installed `@playwright/test` needs a browser build that isn't cached, run `npx playwright install chromium`.
- **One test, "full flow: onboarding → plan → detail → exports":**
  - Use event `synthetic-703`, goal `7:00:00`, dates 2027-01-04 → 2027-04-25, ceiling 10, male, 30-34. Benchmarks: FTP 250; 5 km 21:00; swim 6:40 for 400 m and 3:10 for 200 m. Recent hours: swim 1.5, bike 4, run 3.
  - Complete the wizard using the keyboard for at least one step: Tab to the fields, type, then Enter.
  - Wait for the plan (up to the timeout) and assert that the heading matches `/On track|No plan reaches/`, and that the text "Predictions are approximate" and at least one "uses … of 10 h" are visible.
  - Open the first workout day, assert that the dialog has a segment table, and close it with Escape.
  - Click both export buttons, and assert that the `download` events have the names `strideopt-plan-<id>.csv` / `.ics`.
  - Run `AxeBuilder` on the goal step, the generating screen (when it's caught), the plan view and the open dialog. Fail on any violation with impact `serious` or `critical`.
  - Assert that the page has no horizontal scroll at 375 px (`scrollWidth <= clientWidth`).
- **README sections:**
  - Setup (Node 22, `npm ci`).
  - Scripts.
  - Env vars.
  - Mock outcome triggers (the `:01`/`:02`/`:03` table).
  - Running against the real API: `uv run optimiser events build-fixture --db data/events.sqlite3`, `uv run uvicorn api.main:app`, `npm run dev:real`.
  - Refreshing API types (`npm run api:snapshot && npm run api:types`).
  - The tests (unit, contract, e2e and `e2e:real`).
  - Known contract differences (from Part 1).

- [ ] **Step 1:** Write `flow.spec.ts` as above.
- [ ] **Step 2:** Run `npm run e2e`. Expect it to pass in both projects; if it fails, fix the app (not the assertions), using `superpowers:systematic-debugging`.
- [ ] **Step 3:** Write `web/README.md`.
- [ ] **Step 4:** Run `npm run typecheck`, `npm run lint`, `npm test`, `npm run build` and `npm run e2e`. All pass.
- [ ] **Step 5:** Commit with `test(web): end-to-end flow against the mock; README`.

### Task 11: Integration with the real API (brief §5.7)

**Files:**
- Modify `web/openapi.json`, `web/src/api/schema.d.ts`, and any `web/src` file needed to fix a mismatch.
- Modify `web/README.md` ("Known contract differences") and the "Contract report" section at the end of this plan.

**Interfaces:**
- **Consumes:** everything above. Produces no new code interfaces.

- [ ] **Step 1:** From the repo root, start the real API:
  - `mkdir -p data`
  - `uv run optimiser events build-fixture --db data/events.sqlite3`
  - `uv run uvicorn api.main:app --port 8000`, in the background; record the PID.

  Check that `curl -s localhost:8000/api/health` returns `{"status":"ok"}`.
- [ ] **Step 2:** Run `npm run api:snapshot && npm run api:types`. Check `git diff web/openapi.json web/src/api/schema.d.ts`; an empty diff is expected, since Task 1 used the same schema. Run `npm run typecheck`, and fix any mismatch in `web/` only.
- [ ] **Step 3:** Run `npm run e2e:real`, which takes about 20–30 s per plan, and expect a pass. If something fails because of a contract difference, fix it in `web/` only when the API matches Part 1's contract. Otherwise record it.
- [ ] **Step 4:** Stop uvicorn by its PID. Write the contract report: a "Contract report" section at the end of this file, mirrored in the README, listing every difference found. At least:
  - the 422 schema declares a list but the API sends a string;
  - `Content-Disposition` isn't exposed through CORS;
  - the additive fields.
- [ ] **Step 5:** Run `npm run typecheck`, `npm run lint`, `npm test` and `npm run build`. All pass.
- [ ] **Step 6:** Commit with `chore(web): verify against the real API; contract report`.


## Contract report

Verified on 2026-12-02 against the real API (`uv run uvicorn api.main:app --port 8000`, fixture DB from `optimiser events build-fixture`). `npm run api:snapshot && npm run api:types` gave no change in parsed content (the regenerated `openapi.json` differed only in `0.0` versus `0` number formatting, so per ruling R1 the committed file was kept), and `schema.d.ts` was identical. `npm run e2e:real` passed (1 test, 24 s; the real plan took about 20 s). No `web/src` change was needed. Nothing in `api/` was modified; the backend suggestions below are for the owner to decide.

Two references are used. "The contract" is the agreed HTTP contract (`docs/spec.md` section 10.1, the API table and `PlanResult`). The OpenAPI snapshot (`web/openapi.json`) is what the API publishes. Entries are grouped by which of the two the API differs from.

### Group 1. The API differs from its own OpenAPI schema

These are real mismatches: the generated client types and the live behaviour disagree.

1. **Error bodies are a string, but 422 is declared as a list.**
   - Schema says: 422 is `HTTPValidationError`, whose `detail` is an array of `ValidationError`.
   - API does: `detail` is one string, `"<field>: <message>; <field>: <message>"` for validation errors; 404 and 409 are `{"detail": "<string>"}` too.
   - Evidence, 422: `POST /api/plans` with `goal_time_seconds: -5` returns `422 {"detail":"goal_time_seconds: Input should be greater than 0"}`; an unknown event returns `422 {"detail":"unknown goal_event_id 'nope'"}`; a 1-day block returns `422 {"detail":"the block must be at least 1 full week long"}`.
   - Evidence, 404: `GET /api/plans/doesnotexist` returns `404 {"detail":"unknown job 'doesnotexist'"}`.
   - Evidence, 409: exporting a job that is not done (`GET /api/plans/<id>/export.csv` and `.ics` on a freshly posted plan) returns `409 {"detail":"plan is not ready: status is queued"}`.
   - 500: not observed (no 500 was provoked). Source only: `JsonServerErrors` in `api/main.py` sends `{"detail": "internal server error"}`, so the same shape is expected.
   - UI handling: the client reads `detail` when it is a string and otherwise falls back to a status-based message.
   - Suggested backend change (optional): declare the error responses as `{detail: string}` (`responses=` on the routes), or drop the default 422 entry. Only the OpenAPI document is wrong.

2. **Undeclared 404 (and 409) on the job-status, export and strata routes.**
   - Schema says: `GET /api/plans/{job_id}`, `export.csv` and `export.ics` declare only `200` and `422`.
   - API does: an unknown job id returns `404 {"detail":"unknown job '<id>'"}` on all three. The two export routes also return `409` when the job is not done.
   - Evidence: `GET /api/plans/doesnotexist` and both export routes returned the 404 above; the 409 output is in entry 1.
   - Also `GET /api/events/{id}/strata`: an unknown event id returns `404 {"detail":"unknown event '<id>'"}` (`api/main.py` ~251-252) while `openapi.json` lists only `200` and `422` for it. Verified by reading the source and the snapshot.
   - UI handling: the client reads the `detail` string for any error status (see entry 1).
   - Suggested backend change (optional): add `404` (and `409` on the exports) to `responses=` on these routes, including strata.

3. **`Content-Disposition` is not exposed through CORS.**
   - Schema says: nothing; the export routes declare no response headers.
   - API does: the export responses carry `content-disposition: attachment; filename="strideopt-plan-<job_id>.csv"` (and `.ics`), but no `Access-Control-Expose-Headers` header is sent, so a cross-origin `fetch` from `http://localhost:5173` cannot read it. With that origin the response shows only `access-control-allow-origin: http://localhost:5173` and `vary: Origin`.
   - Evidence: response headers of the export routes with an `Origin` header.
   - UI handling: builds the file name itself, `strideopt-plan-{jobId}.csv` / `.ics`, which matches the server's name.
   - Suggested backend change: add `expose_headers=["Content-Disposition"]` to the `CORSMiddleware` configuration.

### Group 2. The API and its OpenAPI schema agree, but differ from the spec

These fields are declared in the OpenAPI document, are harmless, and are tolerated by the UI through the generated types. Nothing was dropped or renamed. The suggested action is to update the spec (section 10.1) to match the API. No backend change.

4. **Additive result fields.**
   - `result.baseline_finish_seconds` (13050.0 on the fixture plan) is not in the spec's `PlanResult`.
   - `result.search_meta` has `eps_scale` (4.0) and `retries` (0) in addition to the spec's `mode`, `eps`, `layers`, `max_labels`, `runtime_s`.
   - `search_meta.eps` is `{"swim_min": null, "bike_min": null, "run_min": 8.0}`: each per-sport entry (and the whole object) is nullable. The spec does not define the shape of `eps`.
5. **`predicted_splits` is a map, not fixed keys.**
   - The spec lists `predicted_splits: {swim, t1, bike, t2, run}`; the API declares a free-form map of name to seconds and returns only the sports in the event (`{"run": 13380.77...}` for the marathon). The UI reads it as a map.
   - Updating the spec to "a map of the sports in the event" is enough. Explicit sport keys in the schema would be an optional design preference, not a fix.
6. **Segment field names.**
   - The spec lists `segments_absolute: [{duration|distance, target, repeats}]`. The API segments carry `label` (not in the spec), `duration_s` and `distance_m` (nullable, spelled with units), `target` and `repeats`. The day field is `segments_absolute`, as in the spec.

### Group 3. Informational (no mismatch)

- Job status values are `queued`, `running`, `done` and `failed`; a finished job reports `done` with `progress` 1.0. This matches the spec and the UI.
- `POST /api/plans` returns `202 {"job_id": "..."}`, uses `goal_event_id`, `race_date` and `age_group`, and rejects extra request fields with `"<field>: Extra inputs are not permitted"`. A missing field gives one `field: Field required` per field in the same string.
- The exact `error` shape of a `failed` job was not observed: valid input that fails in the engine could not be provoked (the cases tried were rejected up front with 422). The UI relies on the schema (`error` string or null).
