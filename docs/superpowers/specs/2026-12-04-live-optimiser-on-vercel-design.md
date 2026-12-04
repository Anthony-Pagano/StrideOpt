# Live optimiser on Vercel — design

Date: 2026-12-04. Approved in conversation by the owner ("yeah sure you can go ahead"); the calls marked *mine* are open to correction.

## Why

The site at stride-opt.vercel.app shows precomputed plans for sample athletes. The owner wants visitors to get a plan from the real optimiser for their own answers, and does not need the precomputed demo on the live site any more.

## What stands in the way

The API was built for one long-running server: `POST /api/plans` accepts a job, a process pool plans it in the background, the job's state lives in a SQLite file on local disk, and the browser polls `GET /api/plans/{id}` and downloads exports by job id. On Vercel's Python functions a response ends the request's work, instances are short-lived and many, and local disk is neither shared nor kept. So the job-and-polling design cannot work there.

What does fit (Vercel docs, read 2026-12-04): FastAPI apps run as one function; up to 300 s per request, 2 GB and 1 vCPU on the Hobby plan; Python bundles up to 500 MB; about 4 active-CPU hours a month on Hobby (fair-use guideline); one WAF rate-limit rule per project on every plan. A plan at the API's default ε scale 2 takes about 7–21 s and 100–300 MB; the fixture events database builds in about 3 s.

## Approach

**One request, one plan (chosen).** A stateless "run" endpoint plans inside the request and returns the finished plan; exports are produced from a plan the browser sends back. The engine is unchanged; the job API stays for local use.

Rejected: a hosted job store and queue (Vercel Queues or Postgres/Redis) — keeps the polling design but adds paid or extra services and accounts for a demo; a separate always-on host (Render, Fly.io) — the owner asked for Vercel, and free tiers sleep.

## Design

### API (serverless mode)

- `STRIDEOPT_MODE=serverless` (default `server`, today's behaviour). In serverless mode the app starts no process pool and opens no job store; the job endpoints answer 404 with a message saying this deployment plans synchronously.
- `POST /api/plans/run`: same request body and validation as `POST /api/plans`; plans in the request at the configured ε scale (default 2) with the same retry rule as a job; returns 200 with `{goal_event_id, result}` (the same `PlanResultOut` a finished job returns). A plan that exceeds `STRIDEOPT_RUN_TIMEOUT_S` (default 240, below Vercel's 300 s) fails with 504 and a one-line message; no feasible schedule is 422 as for a job's failure text. Available in both modes, so it is tested and usable locally.
- Exports: `POST /api/exports/plan.csv` and `POST /api/exports/plan.ics` take a `PlanResultOut` and return the file, using the existing `to_csv` and `to_ics` (ICS uid from a hash of the plan, stamp = now). Body size well under Vercel's 4.5 MB (a plan is 40–70 KB).
- Events database: in serverless mode, if `STRIDEOPT_EVENTS_DB` does not exist the app builds the synthetic fixture there once per instance (default path under `/tmp`), guarded against concurrent builds. *Mine:* build at cold start rather than commit a binary database (about 3 s once per instance).
- Load: at most one plan runs at a time per instance (a lock); a second request waits up to `STRIDEOPT_RUN_QUEUE_S` (default 30) and then gets 503 "busy, try again". Real abuse protection is a Vercel WAF rate-limit rule on the API project, which the deployment guide sets up (*mine:* 5 plan requests per IP per 10 minutes; raised to 10 at the final review, since every "Generate plan" click counts, refused and cached ones included).
- Entrypoint for Vercel: a module exposing `app` built in serverless mode, named in `pyproject.toml` (`[tool.vercel] entrypoint`). A root `vercel.json` for the API project sets `maxDuration` and excludes everything the function does not need (`web/`, `tests/`, `benchmarks/`, `docs/`, `data/`, …) from the bundle.

### Web (live mode)

- `VITE_API_MODE=sync` switches the app to the run endpoint. Generating a plan sends one request and shows the generating screen with an indeterminate "Planning… this usually takes 10–30 seconds" state (no percentage, no fake progress).
- The returned plan is kept in the browser (`localStorage`, under a client-generated id) and shown at `/plans/<id>`; a reload works; a link opened in another browser shows "Plan not found" with a sentence saying plans are kept only in the browser that made them. *Mine:* keep the last 10 plans, oldest dropped.
- Exports post the plan to the export endpoints.
- `web/vercel.json` builds the live site (`VITE_API_MODE=sync`, `VITE_API_BASE_URL` = the API project's URL); the demo banner and precomputed plans no longer ship on the live site. The mock, its precomputed plans and the demo build stay for local development and tests (*mine*: removing them would cost the mock-based test suite).

### Deployment (the owner's steps, written into a guide)

Two Vercel projects from the same repository: the existing web project (root `web`) and a new API project (root `.`), with `STRIDEOPT_MODE=serverless` and `STRIDEOPT_CORS_ORIGINS=https://stride-opt.vercel.app`, then the WAF rule. Claude cannot deploy; after the owner deploys, Claude checks the live site.

## Acceptance

1. `POST /api/plans/run` returns the same plan, field and `goal_event_id` as the job path for the same profile (test).
2. Serverless mode starts without a pool or job store, builds the events database when missing, and the job endpoints say they are unavailable (tests).
3. Export endpoints return the same CSV and the same ICS body (apart from uid and stamp) as the job exports for the same plan (tests).
4. Timeout, busy and no-feasible-schedule each give their status and a one-line message (tests).
5. The web app in sync mode creates, shows, reloads and exports a plan, and shows the not-found sentence for an unknown id (unit and e2e tests against a mocked run endpoint).
6. Locally, the API in serverless mode plus `npm run build` in live mode, served, produces a real plan end to end (scripted check, reported).
7. Python and web CI stay green.

## Non-goals

Faster planning, fixing ε-mode under-training (M3-16), accounts or saved plans on a server, real race data on the live site.

## Known limits

- Plan links work only in the browser that made them.
- Visitors' own inputs meet ε-mode's under-training directly; some plans open with thin weeks.
- The Hobby plan's fair-use guideline is about 4 active-CPU hours a month: roughly 700–1,400 plans at 10–20 s each.
- The first request after an idle spell pays the cold start (about 1 s of imports plus about 3 s to build the events database).
