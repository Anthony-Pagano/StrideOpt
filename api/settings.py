"""Service settings, read from STRIDEOPT_* environment variables."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

Mode = Literal["server", "serverless"]
MODES: tuple[Mode, ...] = ("server", "serverless")


class SettingsError(ValueError):
    """An environment variable holds an unusable value."""


def _number(env: Mapping[str, str], name: str, default: float, *, integer: bool = False) -> float:
    raw = env.get(name)
    if raw is None:
        return default
    try:
        value = int(raw) if integer else float(raw)
    except ValueError:
        kind = "an integer" if integer else "a number"
        raise SettingsError(f"{name} must be {kind}, got {raw!r}") from None
    if not value > 0:  # also rejects nan
        raise SettingsError(f"{name} must be greater than 0, got {raw!r}")
    return value


def _cap(
    env: Mapping[str, str], name: str, default: float | None, *, integer: bool = False
) -> int | float | None:
    """An optional limit: `default` (None: no limit) unless the variable is set."""
    if env.get(name) is None:
        return default
    value = _number(env, name, 0, integer=integer)
    return int(value) if integer else float(value)


def _non_negative_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} must be an integer, got {raw!r}") from None
    if value < 0:
        raise SettingsError(f"{name} must be 0 or more, got {raw!r}")
    return value


def _origins(raw: str) -> tuple[str, ...]:
    """Comma-separated origins, without a trailing "/": a browser's Origin header never ends in
    one, so "https://x.vercel.app/" would match nothing."""
    origins = (o.strip().rstrip("/") for o in raw.split(","))
    return tuple(o for o in origins if o)


def _mode(env: Mapping[str, str]) -> Mode:
    raw = env.get("STRIDEOPT_MODE", "server")
    if raw not in MODES:
        raise SettingsError(f"STRIDEOPT_MODE must be 'server' or 'serverless', got {raw!r}")
    return cast(Mode, raw)


@dataclass(frozen=True)
class Settings:
    events_db: Path = Path("data/events.sqlite3")
    jobs_db: Path = Path("data/jobs.sqlite3")
    max_workers: int = 2
    job_timeout_s: float = 600.0
    eps_scale: float = 2.0
    cors_origins: tuple[str, ...] = ("http://localhost:5173",)
    # "server": jobs in a process pool (one long-running process). "serverless": no pool and
    # no job store; plans are made inside POST /api/plans/run.
    mode: Mode = "server"
    run_timeout_s: float = 240.0
    run_queue_s: float = 30.0
    # Caps on what POST /api/plans/run accepts (None: no cap). They bound how long one plan
    # can take on a public serverless deployment, where long blocks at high hours are slow.
    max_block_weeks: int | None = None
    max_weekly_hours: float | None = None
    # Entries of POST /api/plans/run's in-memory cache (0: no cache).
    run_cache_size: int = 64

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Settings:
        origins = env.get("STRIDEOPT_CORS_ORIGINS")
        mode = _mode(env)
        serverless = mode == "serverless"
        # A serverless instance has no data/ directory of its own; its disk is temporary.
        default_events_db = (
            Path(tempfile.gettempdir()) / "strideopt-events.sqlite3"
            if serverless
            else Path("data/events.sqlite3")
        )
        return cls(
            events_db=Path(env.get("STRIDEOPT_EVENTS_DB", default_events_db)),
            jobs_db=Path(env.get("STRIDEOPT_JOBS_DB", "data/jobs.sqlite3")),
            max_workers=int(_number(env, "STRIDEOPT_MAX_WORKERS", 2, integer=True)),
            job_timeout_s=float(_number(env, "STRIDEOPT_JOB_TIMEOUT_S", 600.0)),
            eps_scale=float(_number(env, "STRIDEOPT_EPS_SCALE", 2.0)),
            cors_origins=(
                _origins(origins)
                if origins is not None
                else ("http://localhost:5173",)
            ),
            mode=mode,
            run_timeout_s=float(_number(env, "STRIDEOPT_RUN_TIMEOUT_S", 240.0)),
            run_queue_s=float(_number(env, "STRIDEOPT_RUN_QUEUE_S", 30.0)),
            max_block_weeks=_cap(
                env, "STRIDEOPT_MAX_BLOCK_WEEKS", 24 if serverless else None, integer=True
            ),
            max_weekly_hours=_cap(
                env, "STRIDEOPT_MAX_WEEKLY_HOURS", 20.0 if serverless else None
            ),
            run_cache_size=_non_negative_int(env, "STRIDEOPT_RUN_CACHE_SIZE", 64),
        )
