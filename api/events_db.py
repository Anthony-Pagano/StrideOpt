"""The events database of a serverless instance: the synthetic fixture, built on first use."""

from __future__ import annotations

import os
import threading
import uuid
from pathlib import Path

from optimiser.config.loader import Config
from optimiser.events.fixture import build_fixture_db


class FixtureOnFirstUse:
    """Builds the synthetic events fixture at `path` the first time it is needed, if no file
    is there. A lock makes concurrent first requests build it once; the build goes to a
    temporary file in the same directory that is then moved into place, so a reader never
    opens a half-built database."""

    def __init__(self, path: Path, config: Config) -> None:
        self.path = Path(path)
        self._config = config
        self._lock = threading.Lock()

    def ensure(self) -> Path:
        if self.path.exists():
            return self.path
        with self._lock:
            if not self.path.exists():
                self.path.parent.mkdir(parents=True, exist_ok=True)
                partial = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex}.partial")
                try:
                    build_fixture_db(partial, self._config)
                    os.replace(partial, self.path)
                finally:
                    partial.unlink(missing_ok=True)
        return self.path
