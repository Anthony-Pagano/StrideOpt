"""SQLite-backed job store shared by the API server and worker processes.

Every method opens its own short-lived connection (WAL, synchronous=NORMAL, 30 s busy timeout),
does its work in one transaction and closes it. Updates are status-guarded so
a late worker cannot overwrite a job the server already failed.
"""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

READ_GRACE_S = 30.0

_COLUMNS = (
    "id, status, progress, error, profile_json, result_json, "
    "created_at, started_at, finished_at"
)


@dataclass(frozen=True)
class JobRow:
    id: str
    status: str
    progress: float
    error: str | None
    profile_json: str
    result_json: str | None
    created_at: float
    started_at: float | None
    finished_at: float | None


class JobStore:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._tx() as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS jobs ("
                "id TEXT PRIMARY KEY, status TEXT NOT NULL, "
                "progress REAL NOT NULL DEFAULT 0, error TEXT, "
                "profile_json TEXT NOT NULL, result_json TEXT, "
                "created_at REAL NOT NULL, started_at REAL, finished_at REAL)"
            )

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self._path, timeout=30)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA busy_timeout=30000")
            # Per-connection; safe under WAL (a power cut can lose the last commits, never
            # corrupt the file) and saves an fsync per progress write.
            con.execute("PRAGMA synchronous=NORMAL")
            with con:  # commit on success, roll back on error
                yield con
        finally:
            con.close()

    def create(self, profile_json: str, now: float) -> str:
        job_id = str(uuid.uuid4())
        with self._tx() as con:
            con.execute(
                "INSERT INTO jobs (id, status, progress, profile_json, created_at) "
                "VALUES (?, 'queued', 0, ?, ?)",
                (job_id, profile_json, now),
            )
        return job_id

    def get(self, job_id: str) -> JobRow | None:
        with self._tx() as con:
            r = con.execute(
                f"SELECT {_COLUMNS} FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return JobRow(*r) if r else None

    def start(self, job_id: str, now: float) -> bool:
        with self._tx() as con:
            cur = con.execute(
                "UPDATE jobs SET status='running', started_at=? "
                "WHERE id=? AND status='queued'",
                (now, job_id),
            )
            return cur.rowcount > 0

    def set_progress(self, job_id: str, progress: float) -> None:
        with self._tx() as con:
            con.execute(
                "UPDATE jobs SET progress=? WHERE id=? AND status='running'",
                (progress, job_id),
            )

    def finish_done(self, job_id: str, result_json: str, now: float) -> bool:
        with self._tx() as con:
            cur = con.execute(
                "UPDATE jobs SET status='done', progress=1.0, result_json=?, "
                "finished_at=? WHERE id=? AND status='running'",
                (result_json, now, job_id),
            )
            return cur.rowcount > 0

    def finish_failed(self, job_id: str, error: str, now: float) -> bool:
        with self._tx() as con:
            cur = con.execute(
                "UPDATE jobs SET status='failed', error=?, finished_at=? "
                "WHERE id=? AND status IN ('queued','running')",
                (error, now, job_id),
            )
            return cur.rowcount > 0

    def fail_unfinished(self, error: str, now: float) -> int:
        with self._tx() as con:
            cur = con.execute(
                "UPDATE jobs SET status='failed', error=?, finished_at=? "
                "WHERE status IN ('queued','running')",
                (error, now),
            )
            return cur.rowcount

    def fail_if_overdue(
        self, job_id: str, now: float, limit_s: float, error: str
    ) -> bool:
        with self._tx() as con:
            cur = con.execute(
                "UPDATE jobs SET status='failed', error=?, finished_at=? "
                "WHERE id=? AND status='running' AND ? - started_at > ?",
                (error, now, job_id, now, limit_s),
            )
            return cur.rowcount > 0
