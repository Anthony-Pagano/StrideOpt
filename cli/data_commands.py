import dataclasses
import json
import sys

from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from cli.common import database_errors, load_profile, require_db_file
from cli.errors import CliError
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.events.db import open_db
from optimiser.events.fixture import build_fixture_db
from optimiser.profile.prepare import PlanInputs, prepare_inputs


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
    except ValueError as e:  # e.g. a reserved generic-race id holding another race
        raise CliError(f"cannot build the fixture in {args.db}: {e}")
    sys.stdout.write(json.dumps(dataclasses.asdict(report)) + "\n")
    return 0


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
                      "clamped": s.clamped, "benchmark_split_seconds": s.benchmark_split_s,
                      "potential_z": s.potential_z, "potential_split_seconds": s.potential_split_s,
                      "deficit_z": s.deficit_z, "carryover_z": s.carryover_z}
                     for s in x.baseline.sports.values()],
        "transition_seconds": dict(x.transition_seconds),
        "baseline_finish_seconds": x.baseline_finish_seconds,
        "goal_seconds": p.goal_time_seconds,
        "workouts_in_scope": len(x.workouts),
    }


def _profile_check(args) -> int:
    profile = load_profile(args.profile)
    require_db_file(args.db)
    try:
        with database_errors(args.db):
            config, catalogue = load_config(), load_catalogue()
            with Session(open_db(args.db, create=False)) as session:
                inputs = prepare_inputs(profile, session, config, catalogue)
    except ValueError as e:
        raise CliError(f"cannot prepare profile: {e}")
    _print_json(_summary(inputs))
    return 0


def run(args) -> int | None:
    if args.command == "events":
        return _build_fixture(args)
    if args.command == "profile":
        return _profile_check(args)
    return None
