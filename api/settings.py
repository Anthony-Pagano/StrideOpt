"""Service settings, read from STRIDEOPT_* environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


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


@dataclass(frozen=True)
class Settings:
    events_db: Path = Path("data/events.sqlite3")
    jobs_db: Path = Path("data/jobs.sqlite3")
    max_workers: int = 2
    job_timeout_s: float = 600.0
    eps_scale: float = 2.0
    cors_origins: tuple[str, ...] = ("http://localhost:5173",)

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Settings:
        origins = env.get("STRIDEOPT_CORS_ORIGINS")
        return cls(
            events_db=Path(env.get("STRIDEOPT_EVENTS_DB", "data/events.sqlite3")),
            jobs_db=Path(env.get("STRIDEOPT_JOBS_DB", "data/jobs.sqlite3")),
            max_workers=int(_number(env, "STRIDEOPT_MAX_WORKERS", 2, integer=True)),
            job_timeout_s=float(_number(env, "STRIDEOPT_JOB_TIMEOUT_S", 600.0)),
            eps_scale=float(_number(env, "STRIDEOPT_EPS_SCALE", 2.0)),
            cors_origins=(
                tuple(o.strip() for o in origins.split(",") if o.strip())
                if origins is not None
                else ("http://localhost:5173",)
            ),
        )
