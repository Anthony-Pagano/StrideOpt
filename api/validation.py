"""Profile validation: turns a ProfileRequest into an engine Profile, or a clear message."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import ValidationError
from sqlalchemy.orm import Session

from api.schemas import GENDER_TO_ENGINE, CapField, ProfileRequest
from optimiser.catalogue.schema import Catalogue
from optimiser.config.loader import Config, ConfigError
from optimiser.events.db import Event
from optimiser.events.types import event_type
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.profile.prepare import prepare_inputs
from optimiser.profile.schema import Profile

MIN_BLOCK_DAYS = 7
MAX_BLOCK_DAYS = 52 * 7


class ProfileInvalid(Exception):
    """The profile cannot be planned; str(e) is the 422 message, and `field` names the input a
    deployment's cap refuses (None for every other reason)."""

    def __init__(self, message: str, field: CapField | None = None) -> None:
        super().__init__(message)
        self.field = field


NOT_JSON = "request body is not valid JSON"
_VALUE_ERROR_PREFIX = "Value error, "


def format_errors(errors: Sequence[Mapping]) -> str:
    """Join pydantic / FastAPI errors into one message: `field.path: message; ...`."""
    if any(err.get("type") == "json_invalid" for err in errors):
        return NOT_JSON
    parts = []
    for err in errors:
        loc = [str(p) for p in err["loc"]]
        if loc and loc[0] == "body":
            loc = loc[1:]
        msg = str(err["msg"]).removeprefix(_VALUE_ERROR_PREFIX)
        parts.append(f"{'.'.join(loc)}: {msg}")
    return "; ".join(parts)


def check_caps(
    req: ProfileRequest, max_block_weeks: int | None, max_weekly_hours: float | None
) -> None:
    """A deployment's limits on what it plans (None: no limit), beyond the profile rules."""
    if max_block_weeks is not None:
        if (req.race_date - req.block_start_date).days > max_block_weeks * 7:
            raise ProfileInvalid(
                f"blocks longer than {max_block_weeks} weeks are not available on this deployment",
                field="block_weeks",
            )
    if max_weekly_hours is not None and req.weekly_hours_ceiling > max_weekly_hours:
        raise ProfileInvalid(
            f"weekly hours above {max_weekly_hours:g} are not available on this deployment",
            field="weekly_hours",
        )


def check_profile(
    req: ProfileRequest, session: Session, config: Config, catalogue: Catalogue
) -> Profile:
    days = (req.race_date - req.block_start_date).days
    if days <= 0:
        raise ProfileInvalid("race_date must be after block_start_date")
    if days < MIN_BLOCK_DAYS:
        raise ProfileInvalid("the block must be at least 1 full week long")
    if days > MAX_BLOCK_DAYS:
        raise ProfileInvalid("the block must be at most 52 weeks long")

    event = session.get(Event, req.goal_event_id)
    if event is None:
        raise ProfileInvalid(f"unknown goal_event_id {req.goal_event_id!r}")

    sports = event_type(event.event_type).sports
    if not any(getattr(req.benchmarks, sport, None) is not None for sport in sports):
        raise ProfileInvalid(
            f"at least one benchmark is required for this event's sports ({', '.join(sports)})"
        )

    data = req.model_dump(mode="python")
    data["gender"] = GENDER_TO_ENGINE.get(data["gender"], data["gender"])
    try:
        profile = Profile.model_validate(data)
    except ValidationError as exc:
        raise ProfileInvalid(format_errors(exc.errors())) from exc

    try:
        inputs = prepare_inputs(profile, session, config, catalogue)
        PhysioModelV1(inputs, config)
    except ConfigError:
        raise
    except (ValueError, LookupError) as exc:
        raise ProfileInvalid(str(exc)) from exc
    return profile
