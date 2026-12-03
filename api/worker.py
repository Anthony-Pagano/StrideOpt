"""Background planning job, run in a worker process."""

from __future__ import annotations

import logging
import signal
import time

from sqlalchemy.orm import Session

from api.jobs import JobStore
from api.settings import Settings
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.events.db import EventNotFound, open_db
from optimiser.planning.plan import make_plan
from optimiser.profile.schema import Profile
from optimiser.search.problem import NoFeasibleSchedule

logger = logging.getLogger("api.worker")


def ignore_sigint() -> None:
    """Pool initializer: Ctrl-C signals the whole process group, but only the server should
    react to it; the server stops the workers itself at shutdown."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


class JobTimedOut(Exception):
    """The job ran past its deadline."""


def _plan(store: JobStore, job_id: str, profile_json: str, settings: Settings) -> str:
    deadline = time.monotonic() + settings.job_timeout_s

    def cb(done: int, total: int) -> None:
        store.set_progress(job_id, done / total)
        if time.monotonic() > deadline:
            raise JobTimedOut

    profile = Profile.model_validate_json(profile_json)
    config = load_config()
    catalogue = load_catalogue()
    engine = open_db(settings.events_db, create=False)
    try:
        with Session(engine) as session:
            result = make_plan(
                profile, session, config, catalogue,
                mode="eps", eps_scale=settings.eps_scale, progress=cb,
            )
    finally:
        engine.dispose()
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
            store.finish_failed(job_id, f"no feasible schedule: {e}", time.time())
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
