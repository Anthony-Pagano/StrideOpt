"""Vercel entrypoint (`[tool.vercel] entrypoint` in pyproject.toml): the API in serverless
mode, configured from the environment. Vercel runs it as one Python function."""

from __future__ import annotations

import os
import sys
from pathlib import Path

try:
    import optimiser  # noqa: F401  (installed with the project, as `uv sync` does)
except ModuleNotFoundError:  # the dependencies were installed without the project itself
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))

from api.main import create_app  # noqa: E402
from api.settings import Settings  # noqa: E402

# Serverless whatever STRIDEOPT_MODE says: a process pool and a job store cannot work there.
app = create_app(Settings.from_env({**os.environ, "STRIDEOPT_MODE": "serverless"}))
