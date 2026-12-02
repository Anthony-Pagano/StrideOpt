"""Profile and database helpers shared by the commands that read an athlete profile."""
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import DatabaseError

from cli.errors import CliError
from optimiser.config.loader import ConfigError
from optimiser.events.db import DistributionNotFound, EventNotFound, NotAnEventsDatabase
from optimiser.profile.schema import Profile


def load_profile(path: str) -> Profile:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise CliError(f"cannot read profile file {path}: {getattr(e, 'strerror', None) or e}")
    try:
        raw = json.loads(text)
    except ValueError as e:
        raise CliError(f"invalid JSON in {path}: {e}")
    try:
        return Profile.model_validate(raw)
    except ValidationError as e:
        details = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'profile'}: {err['msg']}" for err in e.errors())
        raise CliError(f"invalid profile: {details}")


def require_db_file(db: str) -> None:
    if not Path(db).is_file():
        raise CliError(f"database file not found: {db}")


@contextmanager
def database_errors(db: str) -> Iterator[None]:
    """Turn the lookup, config and database errors both profile commands share into CliError."""
    try:
        yield
    except (EventNotFound, DistributionNotFound, NotAnEventsDatabase, ConfigError) as e:
        raise CliError(str(e))
    except DatabaseError as e:
        raise CliError(f"cannot read database {db}: {getattr(e, 'orig', None) or e}")
