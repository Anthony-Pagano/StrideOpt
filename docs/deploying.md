# Deploying StrideOpt on Vercel

The live site is two Vercel projects built from this one repository:

- **the API project** (new): the FastAPI app, run as one Python function in serverless mode. It plans inside each
  `POST /api/plans/run` request and keeps no state between requests.
- **the web project** (the existing one, served at <https://stride-opt.vercel.app>): the web app as a static site,
  built in live mode so it sends visitors' answers to the API project.

Do the steps in order: each needs the one before it. The labels quoted below for Vercel's dashboard (buttons,
menus, fields) are from Vercel's documentation, not checked against the dashboard itself, which changes from time
to time: if one is not where a step says, look for the nearest equivalent.

Two rules hold throughout:

- **Every change to a project's environment variables needs a redeploy** before it takes effect: in the project,
  open **Deployments**, the newest production deployment's **⋯** menu, then **Redeploy**. (Redeploy builds the same
  commit again with the current variables.)
- **`<api-domain>` below is the API project's production domain**, shown in the project's **Domains** (for example
  `https://<name>.vercel.app`). Not the address of one deployment (the long one with a hash in it, shown on each
  deployment's page): those sit behind Vercel's deployment protection and answer with a login page.

Before you start, you can run the same stack on your own machine (the API's Vercel entrypoint in serverless mode,
the live build, a real browser): `scripts/check_live_stack.sh` from the repository root (see the comment at its top).

## Step 0. Merge the pull request

Vercel builds `main`, so merge the `live-optimiser` pull request first.

**What happens next, and is expected:** the existing web project rebuilds from `main`, now with
`npm run build:live`, and that build **fails** with "VITE_API_BASE_URL is not set…". The site keeps serving its
last good deployment (the old demo) until step 5 sets the variable. A pull request's preview build of the web
project fails the same way.

## Step 1. Create the API project

1. In Vercel, add a new project and import this repository (the same one the web project uses).
2. **Root directory:** leave it as the repository root (`./`), not `web`.
3. **Framework:** FastAPI. Vercel detects it from `pyproject.toml`, whose `[tool.vercel]` section names the
   entrypoint (`api.vercel_app:app`); if the framework shows anything else, choose FastAPI. Leave the build, install
   and output settings at their defaults. Vercel reads the Python version (3.12) from `.python-version`.
4. **Environment variables:** you can set them on this import screen now (step 2 lists them); if you do, step 2's
   redeploy is not needed.
5. Deploy.

The root `vercel.json` sets the function's maximum duration to 300 s (`maxDuration`) and keeps the folders the
function does not need out of its bundle. A maximum duration of 300 s needs **Fluid compute**, which is on by
default for new projects; if the build rejects the value, turn Fluid compute on in the project's **Functions**
settings and redeploy.

**Success looks like:** the deployment finishes as **Ready**; the deployment's list of functions shows one
function, the FastAPI app (`api/vercel_app.py`), not one per file in `api/`; and the project's **Domains** shows its
production domain, such as `https://<name>.vercel.app`. Write that domain down: it is `<api-domain>` from here on.

## Step 2. Set the API's environment variables, then redeploy

In the API project, **Settings → Environment Variables**, for **Production**:

- `STRIDEOPT_MODE` = `serverless`
- `STRIDEOPT_CORS_ORIGINS` = `https://stride-opt.vercel.app` (the web app's origin: scheme and host; several
  origins are separated by commas; a trailing `/` is removed)

The other `STRIDEOPT_*` settings have serverless defaults (`api/README.md`, "Settings"): blocks of at most 24
weeks, at most 20 weekly hours, a 240 s limit per plan, ε scale 2.

Then redeploy (**Deployments → ⋯ → Redeploy**), unless you set both on the import screen in step 1.

**Success looks like:** a new production deployment, **Ready**, made after the variables were saved.

## Step 3. Check the API

In a terminal, set the domain once (replace the placeholder with your API project's production domain), then
ask for the health check and the races:

```sh
API=https://<your-api-domain>
curl -i "$API/api/health"
curl "$API/api/events"
```

**Success looks like:** the first answers `HTTP/2 200` and `{"status":"ok"}`; the second lists the four generic
races (`10k`, `half_marathon`, `marathon`, `ironman_70_3`). The first request after an idle spell is slower: the
instance starts and builds its events database (about a second or two).

The API's root, `$API/`, answers `{"detail":"Not Found"}`: that is expected, the API has no page there. Its
documentation is public at `$API/docs` (and the schema at `$API/openapi.json`).

To check that the function can plan, ask for one short plan (a 6-week 10 km block; it answers in about a second):

```sh
curl -i -X POST "$API/api/plans/run" -H 'Content-Type: application/json' \
  -d '{"goal_event_id":"10k","goal_time_seconds":2880,"block_start_date":"2027-01-04","race_date":"2027-02-15","weekly_hours_ceiling":6,"gender":"male","age_group":"30-34","benchmarks":{"run":{"ten_k_seconds":3000}},"recent_weekly_hours":{"swim":0,"bike":0,"run":3}}'
```

**Success looks like:** `HTTP/2 200`, a header `x-strideopt-cache: miss`, and a JSON body that starts with
`{"goal_event_id":"10k","result":{`. Sent again soon after, it usually answers `x-strideopt-cache: hit` (when it
reaches the same warm instance).

If any of this fails, see "First-deploy problems" below.

## Step 4. Rate limit the planner

Each plan costs CPU time, and the Hobby plan allows about 4 active-CPU hours a month (fair use), so limit how often
one visitor can plan. Vercel's firewall offers one rate-limit rule per project on Hobby; this is that rule. In the
**API project**:

1. **Firewall → Configure → + New Rule.** Give it a name, such as "Plan requests".
2. **If:** **Request Path** **Equals** `/api/plans/run`. If a condition on the method is offered, add **Method**
   equals `POST` too (without it, the browser's preflight `OPTIONS` request also counts, about once per visitor
   every 10 minutes).
3. **Then:** **Rate Limit**, **Fixed Window**, **Time Window** `600` s, **Request Limit** `10`, keyed on **IP**,
   with the action **Too Many Requests (429)**.
4. **Save Rule**, then **Review Changes** and **Publish**. A saved rule does nothing until it is published.

The first time, a dialog about pricing may appear: the Hobby plan includes 1,000,000 allowed requests.

The limit is 10 rather than fewer because every "Generate plan" click counts, including ones the API refuses at
once (a 422) and ones it answers from its cache. Lower it if the CPU hours run short. Step 7 checks the rule; do it
last, since it uses up your own address's allowance for 10 minutes.

**Success looks like:** the rule is listed in the firewall as published (active).

## Step 5. Point the web project at the API, then redeploy

The web project keeps its settings: root directory `web`, where `web/vercel.json` builds the live site with
`npm run build:live` (live mode; neither the mock API nor its precomputed plans are in the bundle).

1. In the **web project**, **Settings → Environment Variables**, for **Production**: `VITE_API_BASE_URL` =
   `https://<your-api-domain>` (the same production domain as in step 3, starting with `https://`; a trailing slash
   does no harm).
2. Redeploy the web project (**Deployments → ⋯ → Redeploy**). The variable is read when the site is built, so the
   site uses it only after a new build.

**Success looks like:** the new deployment's build log runs `npm run build:live` and the deployment is **Ready**
(the failed build from step 0 is now behind it).

## Step 6. Check the site

Open <https://stride-opt.vercel.app> (reload it, so the browser does not show the old demo from its cache).

**Success looks like:**

- no demo banner, and the first step's race list shows the four races (the browser has reached the API, so the
  origin is allowed);
- answering the questions and choosing "Generate plan" shows "Building your plan", then the plan at
  `/plans/<id>`, with the race, the predicted splits and the calendar;
- reloading that page shows the same plan, and "Download CSV" downloads the plan.

## Step 7. Check the rate limit

Send 11 requests to the planner, as the site does (with its origin), each with an empty body: the API refuses an
empty body at once with 422, so nothing is planned, but each request counts against the limit.

```sh
API=https://<your-api-domain>
for i in $(seq 1 11); do
  curl -s -o /dev/null -w "$i: %{http_code}\n" -X POST "$API/api/plans/run" \
    -H 'Origin: https://stride-opt.vercel.app' -H 'Content-Type: application/json' -d '{}'
done
```

**Success looks like:** requests 1 to 10 print `422`, and request 11 prints `429`. (If you generated plans in the
last 10 minutes, those count too, and the `429` comes sooner.) Your address is then limited for the rest of the
window: wait up to 10 minutes before planning from it.

On the site, a 429 shows "Too many plans have been requested from your connection recently. The limit resets
within 10 minutes; please try again then." If Vercel's 429 reaches the browser without CORS headers, the browser
cannot read it and the site shows its network-error message instead, which names both causes: "Couldn't reach the
planner. It may be busy, or too many plans were requested from your connection recently (the limit resets within
10 minutes). Please try again shortly."

## First-deploy problems

To read the API's logs: in the API project, open the deployment and its runtime logs (or the project's **Logs**),
and send the request again while watching them.

- **The API project was created before the merge.** Its first build is of the old `main`, which has no FastAPI
  entrypoint: the build fails, or the deployment answers Vercel's `NOT_FOUND`. Fix: merge (step 0). The merge
  builds the API project again from the new `main`; check that its newest production deployment is of the merge
  commit (Redeploy would build the old commit again).
- **The web project's build is red right after the merge**, with "VITE_API_BASE_URL is not set…". Expected (step
  0): steps 1 to 5 fix it, and the old demo stays live meanwhile.
- **`/api/health` answers Vercel's `NOT_FOUND` page, or the deployment lists many functions** (one per file in
  `api/`): the project was not built as the FastAPI app. In the API project's settings, check that the root
  directory is the repository root (`./`) and the framework preset is FastAPI, then redeploy.
- **The build rejects `maxDuration`** (300 s): Fluid compute is off. Turn it on in the project's **Functions**
  settings and redeploy.
- **A login page, or 401**, instead of JSON: you used a deployment's own address, which is behind deployment
  protection. Use the production domain from the project's **Domains** (the "`<api-domain>`" rule at the top).
- **500 with `FUNCTION_INVOCATION_FAILED`**: the app failed to start; the runtime logs show the Python traceback.
  A `SettingsError` names the environment variable whose value it rejects: fix the variable and redeploy. A
  `ModuleNotFoundError` means a dependency was not installed: check the install step of the build log.
- **The site can't reach the API, and the browser's developer console shows a CORS error:** the API's
  `STRIDEOPT_CORS_ORIGINS` is missing, misspelt (it must be exactly `https://stride-opt.vercel.app`), or the API was
  not redeployed after it was set. Fix it in the API project and redeploy the API.
- **The site can't reach the API, with no CORS error in the console:** `VITE_API_BASE_URL` points at a deployment's
  own address (protected) or starts with `http://` (the browser blocks it from an `https://` page): set it to
  `https://<your-api-domain>` and redeploy the web project. Or you are rate limited after testing (step 7): wait
  10 minutes.
- **The site still shows the demo (its banner, the sample athletes):** the web project was not redeployed after
  `VITE_API_BASE_URL` was set, or the browser shows a cached page. Redeploy the web project (step 5) and reload.
- **The 429 never appears in step 7's loop:** the rule was saved but not published (**Review Changes → Publish**),
  or its condition is mistyped (the path must be exactly `/api/plans/run`). Fix it, publish, and run the loop again.
- **A plan request runs until it times out**: the runtime logs show where it stopped.

## What visitors get

- A plan from the real optimiser for their own answers. Most plans take a few seconds; the longest the caps allow
  (a 24-week 70.3 block at 20 hours a week) took up to about 70 s on a laptop and may take longer on Vercel's single
  vCPU (`api/README.md`, "eps_scale and speed"). The first request after an idle spell also starts an instance and
  builds its events database.
- Plans are kept in the visitor's browser only (the last 10). A plan link works only in the browser that made it;
  elsewhere it shows "Plan not found".
- The field of finishers is synthetic, and the plan view says so.
