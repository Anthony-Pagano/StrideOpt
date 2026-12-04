# Deploying StrideOpt on Vercel

The live site is two Vercel projects built from this one repository:

- **the API project** (new): the FastAPI app, run as one Python function in serverless mode. It plans inside each
  `POST /api/plans/run` request and keeps no state between requests.
- **the web project** (the existing one, served at <https://stride-opt.vercel.app>): the web app as a static site,
  built in live mode so it sends visitors' answers to the API project.

Do the steps in this order: the web build needs the API's URL, and the API must allow the web app's origin. Vercel's
dashboard changes its labels from time to time, so the steps say what to set; the names of buttons and fields may
differ from the ones given here.

Before you start, you can run the same stack on your own machine (the API's Vercel entrypoint in serverless mode,
the live build, a real browser): `scripts/check_live_stack.sh` from the repository root (see the comment at its top).

## 1. Create the API project

1. In Vercel, add a new project and import this repository (the same one the web project uses).
2. **Root directory:** leave it as the repository root (`./`), not `web`.
3. **Framework:** FastAPI. Vercel detects it from `pyproject.toml`, whose `[tool.vercel]` section names the entrypoint
   (`api.vercel_app:app`); if the framework shows anything else, choose FastAPI. Leave the build, install and output
   settings at their defaults. The root `vercel.json` already sets the function's maximum duration (300 s, the Hobby
   plan's limit) and keeps the folders the function does not need out of its bundle.
4. **Environment variables** (for Production):
   - `STRIDEOPT_MODE` = `serverless`
   - `STRIDEOPT_CORS_ORIGINS` = `https://stride-opt.vercel.app` (the web app's origin exactly: scheme and host, no
     trailing slash; several origins are separated by commas)

   The other `STRIDEOPT_*` settings have serverless defaults (`api/README.md`, "Settings"): blocks of at most 24
   weeks, at most 20 weekly hours, a 240 s limit per plan, ε scale 2.
5. Deploy.

**Success looks like:** the deployment finishes as ready, and the project has a URL such as
`https://<api-project>.vercel.app` (below, `<api-url>`). The deployment's list of functions shows one function, the
FastAPI app (`api/vercel_app.py`), not one per file in `api/`.

## 2. Check the API

```sh
curl <api-url>/api/health
curl <api-url>/api/events
```

**Success looks like:** the first answers `{"status":"ok"}`; the second lists the four generic races (`10k`,
`half_marathon`, `marathon`, `ironman_70_3`). The first request after an idle spell is slower: the instance starts
and builds its events database (a few seconds).

To check that the function can plan, ask for one short plan (a 6-week 10 km block; it answers in about a second):

```sh
curl -i -X POST <api-url>/api/plans/run -H 'Content-Type: application/json' \
  -d '{"goal_event_id":"10k","goal_time_seconds":2880,"block_start_date":"2027-01-04","race_date":"2027-02-15","weekly_hours_ceiling":6,"gender":"male","age_group":"30-34","benchmarks":{"run":{"ten_k_seconds":3000}},"recent_weekly_hours":{"swim":0,"bike":0,"run":3}}'
```

**Success looks like:** `HTTP/2 200`, a header `x-strideopt-cache: miss`, and a JSON body that starts with
`{"goal_event_id":"10k","result":{`. Sent again soon after, it usually answers `x-strideopt-cache: hit` (when it
reaches the same warm instance).

### If `/api/health` fails

Read the function's logs: in the API project, open the deployment and its runtime logs (or the project's logs), and
send the request again while watching them.

- **Vercel's own 404 page (`NOT_FOUND`)**: the project was not built as the FastAPI app. Check that the root
  directory is the repository root and the framework is FastAPI, then redeploy.
- **500 with `FUNCTION_INVOCATION_FAILED`**: the app failed to start; the logs show the Python traceback.
  A `SettingsError` names the environment variable whose value it rejects (for example a `STRIDEOPT_MODE` other
  than `server` or `serverless`); fix the variable and redeploy. A `ModuleNotFoundError` means a dependency was not
  installed: check the build log's install step.
- **The request runs until it times out**: the logs show where it stopped.

Environment variables apply only to deployments made after they are set: after changing one, redeploy.

## 3. Rate limit the planner

Each plan costs CPU time, and the Hobby plan allows about 4 active-CPU hours a month (fair use), so limit how often
one visitor can plan. Vercel's firewall (WAF) offers rate limiting on every plan, with one rate-limit rule per
project on Hobby; this is that rule. In the **API project's** firewall settings, add a custom rule:

- **If:** the request path equals `/api/plans/run` **and** the method equals `POST`.
- **Then:** rate limit, counted per IP address, at most **5 requests** in a window of **10 minutes**.
- **When the limit is exceeded:** answer **429** (Too Many Requests).

Save the rule and publish it (the firewall may ask you to review and publish changes).

**Success looks like:** a sixth plan request from the same address within 10 minutes answers 429. To check without
planning, send an empty body six times (each counts against the limit and answers 422 at once, since the body is
not a valid profile):

```sh
for i in 1 2 3 4 5 6; do
  curl -s -o /dev/null -w '%{http_code}\n' -X POST <api-url>/api/plans/run \
    -H 'Content-Type: application/json' -d '{}'
done
```

It prints `422` five times, then `429`. Your address is then limited for the rest of the window: wait up to
10 minutes before planning from it. The web app shows a 429 as "Too many plans have been requested just now.
Please wait a minute and try again."

## 4. Point the web project at the API

The web project keeps its settings: root directory `web`, where `web/vercel.json` builds the live site with
`npm run build:live` (live mode; neither the mock API nor its precomputed plans are in the bundle).

1. In the **web project's** environment variables, set `VITE_API_BASE_URL` = `<api-url>` (for example
   `https://<api-project>.vercel.app`; a trailing slash does no harm).
2. Redeploy the web project. The variable is read when the site is built, so the site uses it only after a new
   build.

**Success looks like:** the build log runs `npm run build:live` and finishes; then, on
<https://stride-opt.vercel.app>, with no demo banner:

- the first step's race list shows the four races (the browser has reached the API, so the origin is allowed);
- answering the questions and choosing "Generate plan" shows "Building your plan", then the plan at
  `/plans/<id>`, with the race, the predicted splits and the calendar;
- reloading that page shows the same plan, and "Download CSV" downloads the plan.

### If the web project fails

- **The build stops with "VITE_API_BASE_URL is not set…"**: set the variable (step 4.1) for the environment
  being built, then redeploy.
- **The site says it can't reach the StrideOpt API**: open the browser's developer console. A CORS error means
  the API's `STRIDEOPT_CORS_ORIGINS` is not exactly the site's origin (`https://stride-opt.vercel.app`): fix it in
  the API project and redeploy the API. A failed request to another address means `VITE_API_BASE_URL` is wrong:
  fix it and redeploy the web project.
- **Preview deployments** of the web project have their own addresses, which the API does not allow unless
  you add them to `STRIDEOPT_CORS_ORIGINS`; only the production site is expected to work.

## What visitors get

- A plan from the real optimiser for their own answers. Single-sport plans take about a second on a laptop, a
  16-week 70.3 plan about 5 seconds; Vercel's function has one vCPU, and the first request after an idle spell also
  starts an instance and builds its events database, so allow up to about 30 seconds.
- Plans are kept in the visitor's browser only (the last 10). A plan link works only in the browser that made it;
  elsewhere it shows "Plan not found".
- The field of finishers is synthetic, and the plan view says so.
