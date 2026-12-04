"""Background planning job, run in a worker process."""

from __future__ import annotations

import logging
import signal
import time
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.orm import Session

from api.jobs import JobStore
from api.settings import Settings
from optimiser.catalogue.schema import Catalogue, load_catalogue
from optimiser.config.loader import Config, load_config
from optimiser.events.db import EventNotFound, open_db
from optimiser.planning.plan import make_plan
from optimiser.planning.result import PlanResult
from optimiser.profile.schema import Profile
from optimiser.search.problem import NoFeasibleSchedule

logger = logging.getLogger("api.worker")


def ignore_sigint() -> None:
    """Pool initializer: Ctrl-C signals the whole process group, but only the server should
    react to it; the server stops the workers itself at shutdown."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


class JobTimedOut(Exception):
    """Planning (a job, or a plan made in a request) ran past its deadline."""


def no_feasible_text(exc: NoFeasibleSchedule) -> str:
    """The failure text of a plan the engine found no schedule for (a job's error, a 422)."""
    return f"no feasible schedule: {exc}"


def plan_with_deadline(
    profile: Profile,
    events_db: Path,
    config: Config,
    catalogue: Catalogue,
    *,
    eps_scale: float,
    timeout_s: float,
    on_progress: Callable[[float], None] | None = None,
) -> PlanResult:
    """Plan a profile in ε mode, raising JobTimedOut once planning runs past `timeout_s`.

    The deadline is checked in the engine's progress callback (once per planned day), so the
    stop is cooperative. Both a job and POST /api/plans/run plan through here."""
    deadline = time.monotonic() + timeout_s

    def cb(done: int, total: int) -> None:
        if on_progress is not None:
            on_progress(done / total)
        if time.monotonic() > deadline:
            raise JobTimedOut

    engine = open_db(events_db, create=False)
    try:
        with Session(engine) as session:
            return make_plan(
                profile, session, config, catalogue,
                mode="eps", eps_scale=eps_scale, progress=cb,
            )
    finally:
        engine.dispose()


def _plan(store: JobStore, job_id: str, profile_json: str, settings: Settings) -> str:
    result = plan_with_deadline(
        Profile.model_validate_json(profile_json),
        settings.events_db,
        load_config(),
        load_catalogue(),
        eps_scale=settings.eps_scale,
        timeout_s=settings.job_timeout_s,
        on_progress=lambda p: store.set_progress(job_id, p),
    )
    return result.model_dump_json()


def run_job(job_id: str, settings: Settings) -> None:
    """Run one queued job to a terminal state.

    Before the job is `running` (opening the store, reading the row, starting it) an error
    is raised, so the server's done-callback sees it and fails the still-queued job.
    Once `start()` has succeeded this never raises: every error ends in a status-guarded
    finishing write, or is logged and left to the read-side timeout."""
    store = JobStore(settings.jobs_db)
    row = store.get(job_id)
    if row is None or not store.start(job_id, time.time()):
        return
    try:
        try:
            result_json = _plan(store, job_id, row.profile_json, settings)
        except JobTimedOut:
            store.finish_failed(job_id, f"timed out after {settings.job_timeout_s:g} s", time.time())
        except NoFeasibleSchedule as e:
            store.finish_failed(job_id, no_feasible_text(e), time.time())
        except EventNotFound as e:  # an ingest can remove a race while its job is queued
            store.finish_failed(job_id, str(e), time.time())
        except Exception:
            logger.exception("planning job %s failed", job_id)
            store.finish_failed(job_id, "internal error while planning", time.time())
        else:
            store.finish_done(job_id, result_json, time.time())
    except Exception:
        # The job store failed mid-job: the row stays `running` until the read-side timeout.
        logger.exception("job %s could not be finished", job_id)
