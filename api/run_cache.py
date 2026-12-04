"""The in-memory cache of POST /api/plans/run: identical requests share one stored plan."""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

from optimiser.catalogue.schema import Catalogue
from optimiser.config.loader import Config
from optimiser.profile.schema import Profile


def _digest(value: Any) -> str:
    """SHA-256 of the canonical JSON (sorted keys, no whitespace) of `value`."""
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class RunCache:
    """A thread-safe LRU map from a request key to the stored response body.

    `max_entries` 0 disables it. The lock guards only the map, never a plan, so a hit
    never waits for planning. Two concurrent misses for the same key may both plan (the
    engine is deterministic, so both store the same plan); that is accepted rather than
    making the second wait."""

    def __init__(self, max_entries: int) -> None:
        self.max_entries = max_entries
        self._entries: OrderedDict[str, bytes] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        if self.max_entries <= 0:
            return None
        with self._lock:
            body = self._entries.get(key)
            if body is not None:
                self._entries.move_to_end(key)
            return body

    def put(self, key: str, body: bytes) -> None:
        if self.max_entries <= 0:
            return
        with self._lock:
            self._entries[key] = body
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


class InputFingerprints:
    """Content fingerprints of the model configuration, the catalogue and the events
    database, each computed once and reused while its source is unchanged: the config and
    catalogue objects by identity (both are immutable once loaded), the events database by
    its path, inode, size and modification time (so a rebuilt file is hashed again)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._config: tuple[Config, str] | None = None
        self._catalogue: tuple[Catalogue, str] | None = None
        self._events: dict[Path, tuple[tuple[int, int], str]] = {}

    def config(self, config: Config) -> str:
        with self._lock:
            if self._config is None or self._config[0] is not config:
                values = {p.name: p.value for p in config.provenance()}
                self._config = (config, _digest(values))
            return self._config[1]

    def catalogue(self, catalogue: Catalogue) -> str:
        with self._lock:
            if self._catalogue is None or self._catalogue[0] is not catalogue:
                workouts = [w.model_dump(mode="json") for w in catalogue.workouts]
                self._catalogue = (catalogue, _digest(workouts))
            return self._catalogue[1]

    def events_db(self, path: Path) -> str:
        stat = path.stat()
        signature = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
        with self._lock:
            known = self._events.get(path)
        if known is not None and known[0] == signature:
            return known[1]
        # Hashed outside the lock, so a large file never blocks other requests; two threads
        # may hash the same file, which only costs time.
        digest = hashlib.sha256()
        with path.open("rb") as f:
            while chunk := f.read(1 << 20):
                digest.update(chunk)
        known = (signature, digest.hexdigest())
        with self._lock:
            self._events[path] = known
        return known[1]


def run_key(
    profile: Profile,
    eps_scale: float,
    config_fingerprint: str,
    catalogue_fingerprint: str,
    events_fingerprint: str,
) -> str:
    """The cache key of one plan: the inputs listed in the parameters, which are the ones the
    result is known to depend on (not, for example, code changes while the process runs).

    The profile is the validated engine Profile (after `check_profile`), dumped to JSON
    values, so spellings that validate to the same Profile share a key: key order, `18000`
    versus `18000.0`, the API's gender word versus the engine's letter, and an omitted
    optional benchmark versus an explicit null. Nothing else about the request is used."""
    return _digest({
        "profile": profile.model_dump(mode="json"),
        "eps_scale": eps_scale,
        "config": config_fingerprint,
        "catalogue": catalogue_fingerprint,
        "events": events_fingerprint,
    })
