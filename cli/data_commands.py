import dataclasses
import json
import sys

from sqlalchemy.exc import OperationalError

from cli.errors import CliError
from optimiser.config.loader import load_config
from optimiser.events.fixture import build_fixture_db


def add_parsers(sub) -> None:
    events = sub.add_parser("events", help="events database commands")
    events_sub = events.add_subparsers(dest="events_command", required=True)
    p = events_sub.add_parser("build-fixture", help="build the synthetic events database")
    p.add_argument("--db", required=True, metavar="PATH")


def run(args) -> int | None:
    if args.command != "events":
        return None
    try:
        report = build_fixture_db(args.db, load_config())
    except (OperationalError, OSError) as e:
        detail = getattr(e, "strerror", None) or getattr(e, "orig", None) or e
        raise CliError(f"cannot write database {args.db}: {detail}")
    sys.stdout.write(json.dumps(dataclasses.asdict(report)) + "\n")
    return 0
