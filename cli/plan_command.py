import csv
import json
import math
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from cli.common import database_errors, load_profile, require_db_file
from cli.errors import CliError
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.events.db import open_db
from optimiser.planning.plan import make_plan
from optimiser.planning.result import PlanResult
from optimiser.search.problem import NoFeasibleSchedule

_CSV_COLUMNS = ("date", "workout_id", "name", "sport", "duration_min")


def add_parsers(sub) -> None:
    p = sub.add_parser("plan", help="generate a dated training plan")
    p.add_argument("--profile", required=True, metavar="PATH")
    p.add_argument("--db", required=True, metavar="PATH")
    p.add_argument("--mode", choices=["eps", "exact"], default="eps")
    p.add_argument("--eps-scale", type=float, default=None, metavar="F")
    p.add_argument("--out", metavar="PATH", default=None)
    p.add_argument("--progress", action="store_true")


def _json_text(result: PlanResult) -> str:
    return json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


def _write_csv(handle, result: PlanResult) -> None:
    writer = csv.writer(handle, lineterminator="\n")
    writer.writerow(_CSV_COLUMNS)
    for day in result.days:
        writer.writerow([getattr(day, c) if c != "date" else day.date.isoformat() for c in _CSV_COLUMNS])


def _report_progress(done: int, total: int) -> None:
    sys.stderr.write(f"planning {100 * done // total}%\n")
    sys.stderr.flush()


def _plan(args) -> int:
    if args.eps_scale is not None:
        if args.mode == "exact":
            raise CliError("--eps-scale cannot be combined with --mode exact")
        if not math.isfinite(args.eps_scale) or args.eps_scale <= 0:
            raise CliError("--eps-scale must be a finite number greater than 0")
    out_kind = None
    if args.out is not None:
        out_kind = Path(args.out).suffix.lower()
        if out_kind not in (".json", ".csv"):
            raise CliError(f"--out must end in .json or .csv, got {args.out}")
        if not Path(args.out).parent.is_dir():          # refuse before a search that could take minutes
            raise CliError(f"--out directory does not exist: {Path(args.out).parent}")

    profile = load_profile(args.profile)
    require_db_file(args.db)
    try:
        with database_errors(args.db):
            config, catalogue = load_config(), load_catalogue()
            with Session(open_db(args.db, create=False)) as session:
                result = make_plan(
                    profile, session, config, catalogue, mode=args.mode,
                    eps_scale=1.0 if args.eps_scale is None else args.eps_scale,
                    progress=_report_progress if args.progress else None)
    except NoFeasibleSchedule as e:
        raise CliError(f"no schedule found: {e}")
    except ValueError as e:
        raise CliError(f"cannot plan: {e}")

    if out_kind is None:
        sys.stdout.write(_json_text(result))
        return 0
    try:
        with open(args.out, "w", newline="", encoding="utf-8") as handle:
            if out_kind == ".csv":
                _write_csv(handle, result)
            else:
                handle.write(_json_text(result))
    except OSError as e:
        raise CliError(f"cannot write {args.out}: {e.strerror or e}")
    return 0


def run(args) -> int | None:
    if args.command == "plan":
        return _plan(args)
    return None
