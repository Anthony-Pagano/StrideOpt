"""FastAPI application factory."""

from __future__ import annotations

import hashlib
import json
import logging
import multiprocessing
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.datastructures import State
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.events_db import FixtureOnFirstUse
from api.exports import to_csv, to_ics
from api.jobs import READ_GRACE_S, JobStore
from api.mapping import to_http_result
from api.run_cache import InputFingerprints, RunCache, StoredRun, run_key
from api.schemas import (
    GENDER_FROM_ENGINE,
    EventOut,
    HealthOut,
    JobCreated,
    JobStatusOut,
    PlanResultOut,
    PlanRunOut,
    ProfileRequest,
    RunRefusalOut,
    StrataOut,
)
from api.settings import Settings
from api.validation import ProfileInvalid, check_caps, check_profile, format_errors
from api.worker import (
    JobTimedOut,
    ignore_sigint,
    no_feasible_text,
    plan_with_deadline,
    run_job,
)
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.events.db import (
    SYNTHETIC_SOURCE,
    DistributionNotFound,
    EventDistribution,
    EventNotFound,
    NotAnEventsDatabase,
    field_info,
    get_event_distributions,
    is_generic,
    list_events,
    open_db,
)
from optimiser.events.types import AGE_GROUPS, GENDERS, Stratum, event_type
from optimiser.planning.result import PlanResult
from optimiser.search.problem import NoFeasibleSchedule

logger = logging.getLogger("api.main")

RESTARTED = "server restarted"
WORKER_DIED = "worker process stopped unexpectedly"
INTERNAL_ERROR = "internal error while planning"
SYNC_ONLY = "this deployment plans synchronously: use POST /api/plans/run"
CACHE_HEADER = "X-StrideOpt-Cache"
BUSY = "the planner is busy; try again in a minute"


@contextmanager
def events_session(path: Path) -> Iterator[Session]:
    """Open the events DB, yield a session, and dispose of the engine, all in the calling
    thread. Routes call this in their (sync) bodies rather than through a yield dependency,
    whose setup and teardown FastAPI may run in different threads; SQLite connections must
    be closed in the thread that opened them."""
    engine = open_db(path, create=False)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def job_done_callback(
    store: JobStore,
    job_id: str,
    shutting_down: Callable[[], bool] = lambda: False,
    on_reusable: Callable[[], None] = lambda: None,
) -> Callable[[Future], None]:
    """Fail the job if its future raised. BrokenProcessPool means the worker process died
    ("worker process stopped unexpectedly"); any other exception means run_job failed
    before the job was running, e.g. it could not open the job store ("internal error
    while planning"). While the server is shutting down, or if the future was cancelled at
    shutdown, the job is left as it is for the next startup to fail as "server restarted".
    finish_failed is status-guarded, so a job the worker already finished is left alone.
    When run_job reports an outcome its inputs alone decide, `on_reusable` is called."""

    def done(future: Future) -> None:
        if future.cancelled():
            return
        exc = future.exception()
        if exc is None:
            if future.result() is True:
                on_reusable()
            return
        if shutting_down() or isinstance(exc, (KeyboardInterrupt, SystemExit)):
            logger.warning("job %s: worker stopped during shutdown", job_id)
            return
        if isinstance(exc, BrokenProcessPool):
            logger.error("job %s: worker process failed", job_id, exc_info=exc)
            store.finish_failed(job_id, WORKER_DIED, time.time())
        else:
            logger.error("job %s: could not be started", job_id, exc_info=exc)
            store.finish_failed(job_id, INTERNAL_ERROR, time.time())

    return done


class JsonServerErrors:
    """ASGI middleware: turn an unhandled exception into a JSON 500 and log its traceback
    once. HTTPException and validation errors are handled further in and never get here.
    Unlike an `exception_handler(Exception)` (which Starlette runs in ServerErrorMiddleware,
    outside every user middleware, and then re-raises), this runs inside CORSMiddleware."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def send_tracking(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_tracking)
        except Exception:
            logger.exception("unhandled error in %s %s", scope["method"], scope["path"])
            if started:  # too late for a 500; let the server drop the connection
                raise
            response = JSONResponse(status_code=500, content={"detail": "internal server error"})
            await response(scope, receive, send)


def warn_no_generic_race(events_db: Path, sources: set[str]) -> None:
    """Log how to give a database built before generic races existed its generic races.
    Only a fixture database (every curve synthetic, or none) is told to rebuild the
    fixture: build-fixture would replace a real database's results with synthetic ones."""
    parts = {part for source in sources for part in source.split("; ")}
    if parts <= {SYNTHETIC_SOURCE}:
        logger.warning(
            "events database %s has no generic race (it was built before generic races "
            "existed); rebuild it with: uv run optimiser events build-fixture --db %s",
            events_db, events_db,
        )
    else:
        logger.warning(
            "events database %s has no generic race (it was built before generic races "
            "existed); re-run the ingest that built it (python -m optimiser.events.ingest ... "
            "--db %s), which adds them. Do not use events build-fixture on it: that would "
            "replace its real results with synthetic ones.",
            events_db, events_db,
        )


def stop_workers(pool: ProcessPoolExecutor) -> None:
    """Terminate the pool's worker processes now, even mid-job."""
    terminate = getattr(pool, "terminate_workers", None)
    if terminate is not None:  # Python 3.14+
        terminate()
        return
    # Before 3.14 there is no public way to stop a busy worker: shutdown() only waits for it.
    # Fall back to the executor's private process table (pid -> multiprocessing.Process);
    # it is None once the pool has been shut down, and empty if nothing was ever submitted.
    for process in list((getattr(pool, "_processes", None) or {}).values()):
        process.terminate()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings.from_env()
    pool_lock = threading.Lock()

    def new_pool() -> ProcessPoolExecutor:
        return ProcessPoolExecutor(
            settings.max_workers,
            mp_context=multiprocessing.get_context("spawn"),
            initializer=ignore_sigint,
        )

    def submit(state: State, job_id: str, inputs: tuple[str, str, str] | None = None) -> Future:
        """Submit run_job; if the pool is broken (a worker died), replace it and retry once."""
        pool = state.pool
        try:
            return pool.submit(run_job, job_id, settings, inputs)
        except BrokenProcessPool:
            with pool_lock:
                if state.pool is pool:  # not yet replaced by a concurrent request
                    logger.warning("process pool broken; replacing it")
                    pool.shutdown(wait=False, cancel_futures=True)
                    state.pool = new_pool()
                pool = state.pool
            return pool.submit(run_job, job_id, settings, inputs)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.mode == "serverless":
            # Nothing to start or stop: no pool, no job store, and the events DB is built on
            # first use. The host may not run the lifespan at all, so it must not be needed.
            yield
            return
        config = load_config()
        catalogue = load_catalogue()
        try:
            # Startup check only: routes open their own engine per request (events_session).
            with events_session(settings.events_db) as session:
                has_generic = bool(list_events(session, generic_only=True))
                sources = set(session.scalars(select(EventDistribution.source).distinct()))
        except NotAnEventsDatabase as exc:
            raise RuntimeError(
                f"{exc}. Build one with: uv run optimiser events build-fixture --db {settings.events_db}"
            ) from exc
        if not has_generic:
            warn_no_generic_race(settings.events_db, sources)
        store = JobStore(settings.jobs_db)
        store.fail_unfinished(RESTARTED, time.time())
        app.state.config = config
        app.state.catalogue = catalogue
        app.state.store = store
        app.state.shutting_down = False
        app.state.pool = new_pool()
        try:
            yield
        finally:
            # Flag first, so the callbacks of the killed jobs leave their rows for the next
            # startup to fail as "server restarted"; then stop the workers so exit never
            # waits for a long job.
            app.state.shutting_down = True
            with pool_lock:
                stop_workers(app.state.pool)
                app.state.pool.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title="StrideOpt API", lifespan=lifespan)
    app.state.settings = settings
    app.state.run_lock = threading.Lock()  # POST /api/plans/run: one plan at a time
    run_cache: RunCache[StoredRun] = RunCache(settings.run_cache_size)
    job_cache: RunCache[StoredRun] = RunCache(settings.run_cache_size)
    fingerprints = InputFingerprints()
    app.state.run_cache = run_cache
    app.state.job_cache = job_cache
    fixture_db: FixtureOnFirstUse | None = None
    if settings.mode == "serverless":
        # Loaded here, not in the lifespan, which a serverless host may never run.
        app.state.config = load_config()
        app.state.catalogue = load_catalogue()
        fixture_db = FixtureOnFirstUse(settings.events_db, app.state.config)

    def events_db() -> Path:
        """The events DB; in serverless mode the fixture is built there if it is missing."""
        return fixture_db.ensure() if fixture_db is not None else settings.events_db

    # The job API needs the process pool and the job store: server mode only.
    jobs = APIRouter()
    # Starlette makes the last-added middleware the outermost, so JsonServerErrors (added
    # first) sits inside CORSMiddleware and its 500s get CORS headers too.
    app.add_middleware(JsonServerErrors)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[CACHE_HEADER],
    )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": format_errors(exc.errors())})

    @app.get("/api/health", response_model=HealthOut)
    def health() -> HealthOut:
        return HealthOut(status="ok")

    @app.get("/api/events", response_model=list[EventOut])
    def events(
        include_all: Literal["true", "false"] = Query("false", alias="all"),
    ) -> list[EventOut]:
        with events_session(events_db()) as session:
            listed = list_events(session, generic_only=include_all == "false")
            if not listed:  # a database built before generic races: list what it has
                listed = list_events(session)
            out = []
            for e in listed:
                field = None
                try:
                    field = field_info(session, e.id)
                except (DistributionNotFound, EventNotFound):
                    pass
                except Exception:  # one event's field never fails the whole list
                    logger.exception("event %s: could not describe its field", e.id)
                out.append(EventOut(
                    id=e.id,
                    name=e.name,
                    event_type=e.event_type,
                    location=e.location,
                    sports=list(event_type(e.event_type).sports),
                    generic=is_generic(e),
                    field_source=field.source if field else "",
                    field_synthetic=field.synthetic if field else False,
                    field_races=field.races if field else 0,
                    field_years=field.years if field else "",
                ))
            return out

    @app.get("/api/events/{event_id}/strata", response_model=StrataOut)
    def strata(event_id: str, request: Request) -> StrataOut:
        config = request.app.state.config
        min_n = config.value("events_min_n")
        min_n_pooled = config.value("events_min_n_pooled")
        genders: set[str] = set()
        age_groups: set[str] = set()
        with events_session(events_db()) as session:
            for gender in GENDERS:
                for age_group in AGE_GROUPS:
                    try:
                        get_event_distributions(
                            session, event_id, Stratum(gender, age_group),
                            min_n=min_n, min_n_pooled=min_n_pooled,
                        )
                    except EventNotFound:
                        raise HTTPException(
                            status_code=404, detail=f"unknown event {event_id!r}"
                        )
                    except DistributionNotFound:
                        continue
                    genders.add(gender)
                    age_groups.add(age_group)
        return StrataOut(
            genders=[GENDER_FROM_ENGINE[g] for g in GENDERS if g in genders],
            age_groups=[a for a in AGE_GROUPS if a in age_groups],
        )

    @jobs.post("/api/plans", status_code=202, response_model=JobCreated)
    def create_plan(req: ProfileRequest, request: Request, response: Response) -> JobCreated:
        state = request.app.state
        try:
            with events_session(settings.events_db) as session:
                profile = check_profile(req, session, state.config, state.catalogue)
        except ProfileInvalid as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        store: JobStore = state.store
        inputs = (
            fingerprints.config(state.config), fingerprints.catalogue(state.catalogue),
            fingerprints.events_db(settings.events_db),
        )
        key = run_key(profile, settings.eps_scale, *inputs)
        job_id = store.create(profile.model_dump_json(), time.time())
        stored = job_cache.get(key)
        response.headers[CACHE_HEADER] = "miss" if stored is None else "hit"
        if stored is not None:
            # An identical request already ended in an outcome its inputs alone decide: the
            # new job ends in it at once, without a worker.
            try:
                now = time.time()
                store.start(job_id, now)
                if stored.status == "done":
                    store.finish_done(job_id, stored.body, now)
                else:
                    store.finish_failed(job_id, stored.body, now)
            except Exception:
                logger.exception("job %s could not be finished from the cache", job_id)
                store.finish_failed(job_id, INTERNAL_ERROR, time.time())
            return JobCreated(job_id=job_id)

        def remember() -> None:
            row = store.get(job_id)
            if row is not None and row.status == "done" and row.result_json is not None:
                job_cache.put(key, StoredRun("done", row.result_json))
            elif row is not None and row.status == "failed" and row.error is not None:
                job_cache.put(key, StoredRun("failed", row.error))

        try:
            future = submit(state, job_id, inputs)
        except Exception:
            # The retry on a fresh pool failed too: never leave the job queued with nothing
            # to run it.
            logger.exception("job %s could not be submitted", job_id)
            store.finish_failed(job_id, WORKER_DIED, time.time())
        else:
            future.add_done_callback(
                job_done_callback(store, job_id, lambda: state.shutting_down, remember)
            )
        return JobCreated(job_id=job_id)

    def mapped_result(state: State, result_json: str) -> PlanResultOut:
        return to_http_result(
            PlanResult.model_validate_json(result_json),
            state.config.value("eps_fitness_minutes"),
        )

    def finished_plan(job_id: str, request: Request) -> tuple[PlanResultOut, datetime]:
        row = request.app.state.store.get(job_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"unknown job {job_id!r}")
        if row.status != "done" or row.result_json is None or row.finished_at is None:
            raise HTTPException(
                status_code=409, detail=f"plan is not ready: status is {row.status}"
            )
        stamp = datetime.fromtimestamp(row.finished_at, tz=timezone.utc)
        return mapped_result(request.app.state, row.result_json), stamp

    def attachment(content: str, media_type: str, filename: str) -> Response:
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @jobs.get(
        "/api/plans/{job_id}/export.csv",
        response_class=Response,
        responses={200: {"content": {"text/csv": {}}}},
    )
    def export_csv(job_id: str, request: Request) -> Response:
        result, _ = finished_plan(job_id, request)
        return attachment(
            to_csv(result), "text/csv; charset=utf-8", f"strideopt-plan-{job_id}.csv"
        )

    @jobs.get(
        "/api/plans/{job_id}/export.ics",
        response_class=Response,
        responses={200: {"content": {"text/calendar": {}}}},
    )
    def export_ics(job_id: str, request: Request) -> Response:
        result, stamp = finished_plan(job_id, request)
        return attachment(
            to_ics(job_id, result, stamp), "text/calendar; charset=utf-8",
            f"strideopt-plan-{job_id}.ics",
        )

    @jobs.get("/api/plans/{job_id}", response_model=JobStatusOut)
    def get_plan(job_id: str, request: Request) -> JobStatusOut:
        state = request.app.state
        store: JobStore = state.store
        row = store.get(job_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"unknown job {job_id!r}")
        if row.status == "running":
            timeout = settings.job_timeout_s
            if store.fail_if_overdue(
                job_id, time.time(), timeout + READ_GRACE_S, f"timed out after {timeout:g} s"
            ):
                row = store.get(job_id)
                assert row is not None
        result = None
        if row.status == "done" and row.result_json is not None:
            result = mapped_result(state, row.result_json)
        return JobStatusOut(
            job_id=row.id,
            # One field, not the whole profile: a stricter Profile must not break old jobs.
            goal_event_id=json.loads(row.profile_json)["goal_event_id"],
            status=row.status,
            progress=row.progress,
            error=row.error,
            result=result,
        )

    if settings.mode == "server":
        app.include_router(jobs)
    else:
        def plans_synchronously() -> None:
            raise HTTPException(status_code=404, detail=SYNC_ONLY)

        for method, path in (
            ("POST", "/api/plans"),
            ("GET", "/api/plans/{job_id}"),
            ("GET", "/api/plans/{job_id}/export.csv"),
            ("GET", "/api/plans/{job_id}/export.ics"),
        ):
            app.add_api_route(
                path, plans_synchronously, methods=[method], include_in_schema=False
            )

    def json_response(stored: StoredRun, cache: str) -> Response:
        return Response(
            stored.body, status_code=int(stored.status), media_type="application/json",
            headers={CACHE_HEADER: cache},
        )

    @app.post(
        "/api/plans/run", response_model=PlanRunOut, responses={422: {"model": RunRefusalOut}}
    )
    def run_plan(req: ProfileRequest, request: Request) -> Response:
        """Plan inside the request. FastAPI runs this sync route in a worker thread, so
        waiting for the lock and planning never block the event loop."""
        state = request.app.state
        path = events_db()
        try:
            with events_session(path) as session:
                profile = check_profile(req, session, state.config, state.catalogue)
            check_caps(req, settings.max_block_weeks, settings.max_weekly_hours)
        except ProfileInvalid as exc:
            if exc.field is None:
                raise HTTPException(status_code=422, detail=str(exc))
            refusal = RunRefusalOut(detail=str(exc), field=exc.field)
            return JSONResponse(status_code=422, content=refusal.model_dump())
        # The cache is looked up after validation and the caps, before the planning lock, so
        # a hit never waits for a plan in progress.
        key = run_key(
            profile, settings.eps_scale,
            fingerprints.config(state.config), fingerprints.catalogue(state.catalogue),
            fingerprints.events_db(path),
        )
        stored = run_cache.get(key)
        if stored is not None:
            return json_response(stored, "hit")
        lock: threading.Lock = state.run_lock
        if not lock.acquire(timeout=settings.run_queue_s):
            raise HTTPException(status_code=503, detail=BUSY)
        try:
            result = plan_with_deadline(
                profile, path, state.config, state.catalogue,
                eps_scale=settings.eps_scale, timeout_s=settings.run_timeout_s,
            )
        except JobTimedOut:
            raise HTTPException(
                status_code=504,
                detail=f"planning took longer than {settings.run_timeout_s:g} s",
            )
        except NoFeasibleSchedule as exc:
            # The inputs alone decide it, so an identical request gets the same refusal at once.
            refusal = StoredRun(422, JSONResponse({"detail": no_feasible_text(exc)}).body)
            run_cache.put(key, refusal)
            return json_response(refusal, "miss")
        except EventNotFound as exc:  # removed from the database since it was validated
            raise HTTPException(status_code=422, detail=str(exc))
        finally:
            lock.release()
        body = PlanRunOut(
            goal_event_id=profile.goal_event_id,
            result=to_http_result(result, state.config.value("eps_fitness_minutes")),
        ).model_dump_json().encode("utf-8")
        stored = StoredRun(200, body)
        if not result.search_meta.second_run_cut:   # a cut plan depends on timing, not on the inputs alone
            run_cache.put(key, stored)  # a plan; the only error stored is a refusal, above
        return json_response(stored, "miss")

    @app.post(
        "/api/exports/plan.csv",
        response_class=Response,
        responses={200: {"content": {"text/csv": {}}}},
    )
    def export_posted_csv(result: PlanResultOut) -> Response:
        return attachment(to_csv(result), "text/csv; charset=utf-8", "strideopt-plan.csv")

    @app.post(
        "/api/exports/plan.ics",
        response_class=Response,
        responses={200: {"content": {"text/calendar": {}}}},
    )
    def export_posted_ics(result: PlanResultOut) -> Response:
        # The plan has no job id: its uids come from the plan itself, so exporting the
        # same plan again updates the calendar's events rather than duplicating them.
        canonical = json.dumps(
            result.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        )
        plan_id = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]
        return attachment(
            to_ics(plan_id, result, datetime.now(timezone.utc)),
            "text/calendar; charset=utf-8", "strideopt-plan.ics",
        )

    return app


app = create_app()
