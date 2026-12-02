import argparse
import csv
import json
import sys
from datetime import timedelta
from pathlib import Path

from pydantic import ValidationError

from cli import data_commands, plan_command
from cli.errors import CliError
from cli.toy_instance import ToyInstance
from optimiser.model.toy import ToyEps
from optimiser.search.brute_force import brute_force
from optimiser.search.dp import solve
from optimiser.search.problem import (
    NoFeasibleSchedule, SearchProblem, SearchResult, weekly_minutes)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # one-line message, nothing on stdout
        self.exit(2, f"{self.prog}: error: {message}\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="optimiser")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("solve-toy", help="solve a toy instance")
    p.add_argument("--instance", required=True, metavar="PATH")
    p.add_argument("--mode", choices=["exact", "eps"], default=None)
    p.add_argument("--eps-fitness", type=float, default=None)
    p.add_argument("--eps-fatigue", type=float, default=None)
    p.add_argument("--brute-force", action="store_true")
    p.add_argument("--out", metavar="PATH", default=None)
    data_commands.add_parsers(sub)
    plan_command.add_parsers(sub)
    return parser


def _result_to_dict(problem: SearchProblem, result: SearchResult) -> dict:
    minutes = {w.id: w.duration_min for w in problem.workouts}
    meta = result.meta
    return {
        "qualified": result.qualified,
        "predicted_seconds": result.predicted_seconds,
        "goal_seconds": problem.goal_seconds,
        "miss_seconds": (None if result.qualified
                         else result.predicted_seconds - problem.goal_seconds),
        "total_cost": result.total_cost,
        "days": [
            {"date": (problem.start_date + timedelta(days=d)).isoformat(),
             "workout_id": wid, "duration_min": minutes[wid]}
            for d, wid in enumerate(result.schedule)
        ],
        "weekly_summary": [
            {"week_start": monday.isoformat(), "minutes_used": used,
             "ceiling_minutes": problem.ceiling_minutes}
            for monday, used in weekly_minutes(problem, result.schedule)
        ],
        "search_meta": {
            "mode": meta.mode, "eps": meta.eps, "layers": meta.layers,
            "max_labels": meta.max_labels, "runtime_s": meta.runtime_s,
        },
    }


def _write_csv(handle, plan: dict) -> None:
    writer = csv.writer(handle, lineterminator="\n")
    writer.writerow(["date", "workout_id", "duration_min"])
    for day in plan["days"]:
        writer.writerow([day["date"], day["workout_id"], day["duration_min"]])


def _load_problem(path: str) -> SearchProblem:
    try:
        text = Path(path).read_text()
    except (OSError, UnicodeDecodeError) as e:
        raise CliError(f"cannot read instance file {path}: "
                       f"{getattr(e, 'strerror', None) or e}")
    try:
        raw = json.loads(text)
    except ValueError as e:
        raise CliError(f"invalid JSON in {path}: {e}")
    try:
        return ToyInstance.model_validate(raw).to_problem()
    except ValidationError as e:
        details = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'instance'}: {err['msg']}"
            for err in e.errors())
        raise CliError(f"invalid instance: {details}")
    except ValueError as e:
        raise CliError(f"invalid instance: {e}")


def _run(argv: list[str] | None) -> int:
    args = _build_parser().parse_args(argv)
    for command in (data_commands, plan_command):
        handled = command.run(args)
        if handled is not None:
            return handled

    if args.brute_force and (args.mode == "eps" or args.eps_fitness is not None
                             or args.eps_fatigue is not None):
        raise CliError("--brute-force cannot be combined with --mode eps or eps flags")
    eps_given = args.eps_fitness is not None or args.eps_fatigue is not None
    eps = None
    if args.mode == "eps":
        if args.eps_fitness is None or args.eps_fatigue is None:
            raise CliError("--mode eps requires both --eps-fitness and --eps-fatigue")
        if args.eps_fitness <= 0 or args.eps_fatigue <= 0:
            raise CliError("--eps-fitness and --eps-fatigue must be positive")
        eps = ToyEps(args.eps_fitness, args.eps_fatigue)
    elif eps_given:
        raise CliError("--eps-fitness and --eps-fatigue need --mode eps")

    out_kind = None
    if args.out is not None:
        suffix = Path(args.out).suffix.lower()
        if suffix not in (".json", ".csv"):
            raise CliError(f"--out must end in .json or .csv, got {args.out}")
        out_kind = suffix

    problem = _load_problem(args.instance)
    try:
        if args.brute_force:
            result = brute_force(problem)
        else:
            result = solve(problem, mode=args.mode or "exact", eps=eps)
    except NoFeasibleSchedule as e:
        raise CliError(f"no feasible schedule: {e}")
    except ValueError as e:
        raise CliError(f"cannot solve: {e}")

    plan = _result_to_dict(problem, result)
    if out_kind is None:
        sys.stdout.write(json.dumps(plan, indent=2) + "\n")
        return 0
    try:
        with open(args.out, "w", newline="") as handle:
            if out_kind == ".csv":
                _write_csv(handle, plan)
            else:
                handle.write(json.dumps(plan, indent=2) + "\n")
    except OSError as e:
        raise CliError(f"cannot write {args.out}: {e.strerror or e}")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        return _run(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2
    except CliError as e:
        message = " ".join(str(e).split())
        print(f"optimiser: error: {message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
