import dataclasses
import json
import sys
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from cli.errors import CliError
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import ConfigError, load_config
from optimiser.events.db import DistributionNotFound, EventNotFound, NotAnEventsDatabase, open_db
from optimiser.events.fixture import build_fixture_db
from optimiser.profile.prepare import PlanInputs, prepare_inputs
from optimiser.profile.schema import Profile


def add_parsers(sub) -> None:
    events = sub.add_parser("events", help="events database commands")
    events_sub = events.add_subparsers(dest="events_command", required=True)
    p = events_sub.add_parser("build-fixture", help="build the synthetic events database")
    p.add_argument("--db", required=True, metavar="PATH")
    profile = sub.add_parser("profile", help="athlete profile commands")
    profile_sub = profile.add_subparsers(dest="profile_command", required=True)
    p = profile_sub.add_parser("check", help="prepare a profile and print the derived inputs")
    p.add_argument("--profile", required=True, metavar="PATH")
    p.add_argument("--db", required=True, metavar="PATH")


def _print_json(obj) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def _build_fixture(args) -> int:
    try:
        report = build_fixture_db(args.db, load_config())
    except (DatabaseError, OSError) as e:
        detail = getattr(e, "strerror", None) or getattr(e, "orig", None) or e
        raise CliError(f"cannot write database {args.db}: {detail}")
    sys.stdout.write(json.dumps(dataclasses.asdict(report)) + "\n")
    return 0


def _load_profile(path: str) -> Profile:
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


def _summary(x: PlanInputs) -> dict:
    p, d, a = x.profile, x.distributions, x.baseline.anchors
    return {
        "event": {"id": p.goal_event_id, "event_type": x.event_type.name},
        "stratum": {"gender": x.stratum.gender, "age_group": x.stratum.age_group},
        "distributions": {"pooled": d.pooled, "n": d.n, "source": d.source, "years": d.years},
        "block": {"start_date": p.block_start_date.isoformat(), "race_date": p.race_date.isoformat(),
                  "num_days": p.num_days, "ceiling_minutes": p.ceiling_minutes},
        "anchors": {"ftp_watts": a.ftp_watts, "run_threshold_speed_mps": a.run_threshold_speed_mps,
                    "css_speed_mps": a.css_speed_mps},
        "baseline": [{"sport": s.sport, "z": s.z, "split_seconds": s.split_s, "extrapolated": s.extrapolated,
                      "clamped": s.clamped, "benchmark_split_seconds": s.benchmark_split_s}
                     for s in x.baseline.sports.values()],
        "transition_seconds": dict(x.transition_seconds),
        "baseline_finish_seconds": x.baseline_finish_seconds,
        "goal_seconds": p.goal_time_seconds,
        "workouts_in_scope": len(x.workouts),
    }


def _profile_check(args) -> int:
    profile = _load_profile(args.profile)
    if not Path(args.db).is_file():
        raise CliError(f"database file not found: {args.db}")
    try:
        config, catalogue = load_config(), load_catalogue()
        with Session(open_db(args.db, create=False)) as session:
            inputs = prepare_inputs(profile, session, config, catalogue)
    except (EventNotFound, DistributionNotFound, NotAnEventsDatabase, ConfigError) as e:
        raise CliError(str(e))
    except ValueError as e:
        raise CliError(f"cannot prepare profile: {e}")
    except DatabaseError as e:
        raise CliError(f"cannot read database {args.db}: {getattr(e, 'orig', None) or e}")
    _print_json(_summary(inputs))
    return 0


def run(args) -> int | None:
    if args.command == "events":
        return _build_fixture(args)
    if args.command == "profile":
        return _profile_check(args)
    return None
