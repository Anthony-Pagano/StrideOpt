"""Run the four benchmark modules and render one Markdown report from their results."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections.abc import Callable
from pathlib import Path

from benchmarks import diagnostics, eps_gap, scaling, speedup
from benchmarks.harness import REPO_ROOT, machine_info

DEFAULT_TIMEOUT_S = 900.0
DEFAULT_OUT = "benchmarks/report.md"
TARGET_DAYS = 112                      # 16 weeks
TARGET_RUNTIME_S = 60.0                # the spec's working target, "about one minute"
ENGINES = {"batch": "batch ε-mode", "reference": "reference ε-mode", "exact": "exact mode",
           "brute_force": "brute force"}


def build(quick: bool, timeout_s: float, progress: Callable[[str], None] | None = None) -> dict:
    """Run every benchmark module once and collect the results with the machine description."""
    say = progress or (lambda _msg: None)
    out = {"machine": machine_info(), "quick": quick, "timeout_s": timeout_s}
    for name, module in (("scaling", scaling), ("speedup", speedup), ("eps_gap", eps_gap),
                         ("diagnostics", diagnostics)):
        say(f"running {name} ...")
        t0 = time.perf_counter()
        out[name] = module.run(quick, timeout_s)
        say(f"finished {name} in {time.perf_counter() - t0:.0f} s")
    return out


# ---------------------------------------------------------------- number formatting

def sig3(x: float) -> str:
    """Three significant figures in fixed notation."""
    if x == 0 or not math.isfinite(x):
        return f"{x:g}"
    rounded = float(f"{x:.3g}")                      # round first, then pick the decimals from the rounded value
    d = 2 - math.floor(math.log10(abs(rounded)))
    return f"{rounded:.{d}f}" if d >= 0 else str(int(rounded))


def secs(x: float | None) -> str:
    """A run time: 3 significant figures and a unit."""
    return "—" if x is None else f"{sig3(x)} s"


def mem(x: float | None) -> str:
    return "—" if x is None else f"{x:.0f} MB"


def day_s(x: float | None) -> str:
    """A day-long quantity: seconds with one decimal."""
    return "—" if x is None else f"{x:.1f} s"


def count(x: int | None) -> str:
    return "—" if x is None else f"{x:,}"


def span(rng: dict | None, fmt: Callable[[float], str]) -> str:
    return "—" if not rng or rng.get("min") is None else f"{fmt(rng['min'])} to {fmt(rng['max'])}"


def _cell(text: str) -> str:
    return " ".join(str(text).splitlines()).replace("|", "\\|")


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(_cell(h) for h in header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return lines + [""]


def _k(row: dict) -> str:
    return "catalogue default" if row["k"] is None else str(row["k"])


def _engine(row: dict) -> str:
    name = ENGINES.get(row["engine"], row["engine"])
    scale = row.get("eps_scale")
    return f"{name}, ε scale {scale:g}" if row["engine"] in ("batch", "reference") and scale is not None else name


# ---------------------------------------------------------------- sections

def _header(r: dict) -> list[str]:
    m = r["machine"]
    kind = ("This was a quick run: smaller sizes than the full report, for checking the generator, not for judging speed."
            if r["quick"] else "This was a full-size run.")
    return ["# StrideOpt benchmark report", "",
            f"- Commit: {m['commit']}", f"- Date: {m['date']}",
            f"- Machine: {m['platform']}; processor {m['processor'] or 'unknown'}; {m['cpu_count']} logical CPUs; "
            f"Python {m['python']}",
            f"- Timeout per measurement: {r['timeout_s']:g} s", f"- {kind}", ""]


def _reproduce(r: dict) -> list[str]:
    cmd = "uv run python -m benchmarks.report" + (" --quick" if r["quick"] else "")
    if r["timeout_s"] != DEFAULT_TIMEOUT_S:
        cmd += f" --timeout {r['timeout_s']:g}"
    return ["## How to reproduce", "", "```", cmd, "```", ""]


def _fit_line(fit: dict | None) -> str:
    if fit is None:
        return "Linear fit: fewer than three runs finished: no fit."
    return (f"Linear fit over {fit['points']} finished runs: run time ≈ {sig3(fit['intercept'])} s + "
            f"{sig3(fit['slope'])} s · days, R² = {fit['r2']:.3f}. It describes these points only and is not extrapolated.")


def _length_table(title: str, block: dict) -> list[str]:
    rows = []
    for x in block["rows"]:
        head = [str(x["days"]), _k(x), _engine(x)]
        rows.append(head + ([secs(x["runtime_s"]), mem(x["peak_rss_mb"]), count(x["max_labels"]),
                             count(x["total_labels"])] if x["ok"] else [x["note"], "", "", ""]))
    return [f"**{title}**", ""] + table(
        ["days", "workouts in catalogue (k)", "engine", "run time", "peak memory", "max labels", "total labels"], rows) \
        + [_fit_line(block["fit"]), ""]


def _target_sentence(r: dict) -> str:
    if r["quick"]:
        return "16-week run against the spec's working target of about one minute: not measured in a quick run."
    row = next((x for x in r["scaling"]["block_length_physio"]["rows"] if x["days"] == TARGET_DAYS), None)
    if row is None or not row["ok"]:
        return "16-week run against the spec's working target of about one minute: the 16-week run did not finish."
    verdict = "met" if row["runtime_s"] <= TARGET_RUNTIME_S else "not met"
    return (f"16-week run against the spec's working target of about one minute ({TARGET_RUNTIME_S:g} s): "
            f"measured {secs(row['runtime_s'])}, target {verdict}.")


def _section1(r: dict) -> list[str]:
    s = r["scaling"]
    return (["## 1. Run time and memory against block length", "",
             "Each row is one run in a fresh process. Run time is the search call only. Memory is the peak resident "
             "memory of the measuring process (interpreter, NumPy and instance building included).", ""]
            + _length_table("PhysioModelV1", s["block_length_physio"]) + [_target_sentence(r), ""]
            + _length_table("Toy model", s["block_length_toy"]))


def _section2(r: dict) -> list[str]:
    rows = []
    for x in r["scaling"]["catalogue_size"]["rows"]:
        head = [_k(x), str(x["days"]), _engine(x)]
        rows.append(head + ([secs(x["runtime_s"]), mem(x["peak_rss_mb"]), count(x["max_labels"]),
                             count(x["total_labels"])] if x["ok"] else [x["note"], "", "", ""]))
    return ["## 2. Run time against catalogue size", "",
            "PhysioModelV1, block length fixed, the number of workouts offered (k) varied.", ""] + table(
        ["workouts in catalogue (k)", "days", "engine", "run time", "peak memory", "max labels", "total labels"], rows)


def _describe_engine(x: dict) -> str:
    return f"{_engine(x)} ({x['model']} model, {x['days']} days, k = {_k(x)})"


def _section3(r: dict) -> list[str]:
    out = ["## 3. Speed-up", "",
           "Each ratio is a single comparison on the stated instance and says nothing about other instances.", ""]
    physio_slower = False
    for c in r["speedup"]["rows"]:
        a, b = c["first"], c["second"]
        out += [f"**{c['instance']}**", ""]
        for label, x in (("A", a), ("B", b)):
            line = f"- Engine {label}: {_describe_engine(x)}."
            if not x["ok"]:
                line += f" Did not finish: {x['note']}"
            elif x["engine"] == "brute_force":
                full = f"{x['k'] ** x['days']:,}" if x["k"] is not None else "—"
                line += (f" Schedules that passed every rule (schedules_evaluated): {count(x['schedules_evaluated'])}; "
                         f"size of the full space K^D = {x['k']}^{x['days']} = {full}.")
            out.append(line)
        if c["ok"]:
            shown = sig3(c["ratio"])
            if float(shown) == 1:
                verdict = "- The two engines took about the same time on this instance."
            elif float(shown) < 1:
                verdict = (f"- Engine B ({ENGINES.get(b['engine'], b['engine'])}) was slower than engine A on this "
                           "instance; this is not a speed-up.")
            else:
                verdict = "- Engine B was faster than engine A on this instance."
            out += [f"- On this instance, engine A took {secs(a['runtime_s'])} and engine B took "
                    f"{secs(b['runtime_s'])} (A/B = {shown}).", verdict,
                    "- The two engines returned the same answer." if c["same_answer"] else
                    "- The two engines returned different answers."]
            if c["instance"] == "physio_exact_vs_brute_force" and float(shown) < 1:
                physio_slower = True
        else:
            out.append(f"- {c['note']}")
        out.append("")
    if physio_slower:
        out += ["Decision M3-13 gives this as the reason exact mode is not expected to beat brute force on "
                "PhysioModelV1; here it is measured on this one instance. Exact mode keeps every label whose state "
                "is not dominated; with continuous states almost none are.", ""]
    return out


def _fmt_ratio(rng: dict | None, rows: list[dict], kind: str) -> str:
    """A cost-ratio range; when n = 0 the label states what the rows actually show."""
    if rng is None:
        return "—"
    if rng["n"] > 0:
        return f"{sig3(rng['min'])} to {sig3(rng['max'])} (n = {rng['n']})"
    done = [x for x in rows if x["ok"] and x["goal"] == kind]
    if not done:
        return "no case finished"
    if not any(x["brute_force"]["qualified"] and x["eps"]["qualified"] for x in done):
        if kind == "just_inside" and not any(x["eps"]["qualified"] for x in done):
            return "ε never qualified"
        return "no case with both qualified"
    return "optimum costs zero in every case"


def _instance_text(inst: dict) -> list[str]:
    athletes = []
    for name, changes in inst["athletes"].items():
        rw = changes.get("recent_weekly_hours")
        athletes.append(f"{name}: " + ("the profile's own recent training" if rw is None else
                        "recent weekly hours " + ", ".join(f"{k} {v:g}" for k, v in rw.items())))
    goals = []
    for kind, g in inst["goals"].items():
        base = "t* (brute force's best time)" if g["base"] == "t_star" else "ε-mode's own best time at that scale"
        goals.append(f"{kind}: {base} {g['offset_s']:+g} s")
    return ["**Instance.**", "",
            f"- Block: {inst['days']} training days from {inst['block_start_date']}, race day {inst['race_date']}.",
            f"- Workouts: {', '.join(inst['workout_ids'])}.",
            "- Athletes (they differ only in recent training volume): " + "; ".join(athletes) + ".",
            "- Goal kinds: " + "; ".join(goals) + ".",
            "- ε scales: " + ", ".join(f"{s:g}" for s in inst["eps_scales"]) + ".", ""]


EPS_HEADER = ["athlete", "goal", "ε scale", "goal time", "t*", "brute force: qualified, time, sessions",
              "ε: qualified, time, sessions", "ε time − brute-force time (s)", "cost ratio (ε / brute force)",
              "brute force run time", "ε run time", "note"]


def _eps_rows(rows: list[dict]) -> list[str]:
    body = []
    for x in rows:
        head = [x["athlete"], x["goal"], f"{x['eps_scale']:g}"]
        if not x["ok"]:
            body.append(head + [x["note"]] + [""] * (len(EPS_HEADER) - len(head) - 1))
            continue
        bf, e = x["brute_force"], x["eps"]
        body.append(head + [day_s(x["goal_seconds"]), day_s(x["t_star_seconds"]),
                            f"{'yes' if bf['qualified'] else 'no'}, {day_s(bf['predicted_seconds'])}, {bf['sessions']} sessions",
                            f"{'yes' if e['qualified'] else 'no'}, {day_s(e['predicted_seconds'])}, {e['sessions']} sessions",
                            day_s(x["time_lost_s"]), "—" if x["cost_ratio"] is None else sig3(x["cost_ratio"]),
                            secs(x["brute_force_runtime_s"]), secs(x["eps_runtime_s"]), x["note"]])
    return table(EPS_HEADER, body)


def _section4(r: dict) -> list[str]:
    g = r["eps_gap"]
    all_rows = g["rows"]
    out = ["## 4. ε-mode against brute force", ""]
    bad = {s: v["truth_violations"] for s, v in g["summary"].items() if v["truth_violations"] > 0}
    if bad:
        out += ["**WARNING: truth violations. " + "; ".join(
            f"scale {s}: {n} case(s)" for s, n in bad.items()) + " in which ε-mode beat brute force on the objective, "
            "which brute force as the truth makes impossible. The numbers in this section cannot be relied on until "
            "this is explained.**", ""]
    out += _instance_text(g["instance"])
    rows = []
    for scale, s in g["summary"].items():
        fn = s["just_inside_false_not_qualified"]
        ji = s["cost_ratio"]["just_inside"]
        mine = [x for x in all_rows if f"{x['eps_scale']:g}" == scale]
        rows.append([scale, "—" if s["tightest_goal_margin_s"] is None else day_s(s["tightest_goal_margin_s"]),
                     span(s["far_time_lost_s"], day_s), _fmt_ratio(s["cost_ratio"]["eps_reachable"], mine, "eps_reachable"),
                     _fmt_ratio(ji, mine, "just_inside"), f"{fn['count']} of {fn['of']}",
                     _fmt_ratio(s["cost_ratio"]["easy"], mine, "easy"), str(s["truth_violations"])])
    out += ["**Summary by ε scale.** Tightest goal margin: seconds above the best achievable time that ε-mode still met "
            "on every case. Time lost: ε-mode's predicted time minus brute force's, on goals out of reach. Cost ratio: "
            "ε-mode's total cost over brute force's, over the cases where both engines qualified and the optimum's cost "
            "is above zero; a zero-cost optimum has no ratio and shows \"—\" in the table.", ""]
    out += table(["ε scale", "tightest goal margin", "time lost on out-of-reach goals", "cost ratio, eps_reachable",
                  "cost ratio, just_inside", "just_inside goals ε missed", "cost ratio, easy", "truth violations"], rows)
    margin = g["instance"]["goals"]["just_inside"]["offset_s"]
    out += [f"The goal is used only in the final selection, so ε-mode misses a just-inside goal exactly when its time "
            f"lost on the out-of-reach goal (same athlete, same scale) exceeds the {margin:g}-second margin. The "
            f"just_inside count is not an independent result.", ""]
    out += ["**All rows.**", ""] + _eps_rows(g["rows"])
    out += ["The column \"ε time − brute-force time (s)\" compares the two engines' schedules for the same goal. On a "
            "`far` row brute force's time is the best achievable time, so the value is the time ε-mode lost. On the "
            "other rows brute force returns the cheapest schedule that meets the goal, not the fastest; a negative "
            "value there means ε-mode's schedule was faster than that one, at a higher cost wherever the cost ratio "
            "is above 1, and is not a gain.", ""]
    return out


def _section5(r: dict) -> list[str]:
    d = r["diagnostics"]
    out = ["## 5. Plan diagnostics for the reference athlete", ""]
    if not d["ok"]:
        return out + [d["note"], ""]
    t = d["taper"]
    out += [f"Profile {d['profile']}. ε scale used: {d['eps_scale']:g}; retries: {d['retries']}. One plan, one run: "
            f"{secs(d['runtime_s'])}, peak memory {mem(d['peak_rss_mb'])} (whole measuring process).",
            f"Predicted finish {day_s(d['predicted_finish_seconds'])}; goal {day_s(d['goal_seconds'])}; baseline "
            f"(the race time estimated from the profile's benchmarks: each sport's predicted split plus the median "
            f"transition times) {day_s(d['baseline_finish_seconds'])}; goal {'met' if d['qualified'] else 'not met'}.", ""]
    sessions = {s["week_start"]: s["sessions"] for s in d["sessions_per_week"]}
    out += table(["week starting", "hours", "ceiling hours", "sessions"],
                 [[w["week_start"], f"{w['hours']:.1f}", f"{w['ceiling_hours']:.1f}", str(sessions.get(w["week_start"], "—"))]
                  for w in d["weekly_hours"]])
    out += ["Share of training minutes by sport: " + ", ".join(f"{k} {v:.1%}" for k, v in d["sport_share"].items()) + ".", ""]
    if t["final_week_fraction_of_peak"] is None:
        out += ["Taper: no week of this plan has any training, so there is no peak week and no taper to report."]
    else:
        out += [f"Taper: final week {t['final_week_hours']:.1f} h against a peak week of {t['peak_week_hours']:.1f} h "
                f"(fraction {sig3(t['final_week_fraction_of_peak'])}). The reporting threshold is {t['threshold']:g}: a "
                f"plan is reported as tapering when the final week's hours are below that fraction of the peak "
                f"week's. Taper {'present' if t['present'] else 'not present'} by that rule."]
    if t["final_week_days"] < 7:
        out.append(f"The final week is partial: it has {t['final_week_days']} days, not 7.")
    out += [f"Longest run of rest days: {d['longest_rest_run_days']}; longest run of days without rest: "
            f"{d['days_without_rest_longest_run']}.", ""]
    return out


def _untrained_over_trained_under(rows: list[dict]) -> bool:
    def seen(athlete: str, more: bool) -> bool:
        return any(x["ok"] and x["goal"] == "far" and x["athlete"] == athlete and
                   (x["eps"]["sessions"] > x["brute_force"]["sessions"] if more else
                    x["eps"]["sessions"] < x["brute_force"]["sessions"]) for x in rows)
    return seen("untrained", True) and seen("trained", False)


def _closing(r: dict) -> list[str]:
    inst = r["eps_gap"]["instance"]
    out = ["## What these numbers do not show", "",
           "- Every model parameter is an unfitted placeholder (see model_provenance), so section 5 describes the "
           "machinery, not good training.",
           "- Run times are single runs on one machine; they are not averaged and vary between runs.",
           f"- Section 4 uses brute force as the truth, so it covers only a block of {inst['days']} training days with "
           f"{len(inst['workout_ids'])} workouts. It says nothing measured about the ε gap on full-length blocks.",
           "- The spec's latency target (a 16-week block in about a minute) is compared against section 1 as measured; "
           "nothing here is extrapolated.",
           f"- Section 4 measures {len(inst['athletes'])} athletes that differ only in recent training volume, on one "
           f"{inst['days']}-day block with {len(inst['workout_ids'])} workouts. It supports no rate, no claim about 16-week blocks, and no claim that a finer scale is "
           "always better."]
    if _untrained_over_trained_under(r["eps_gap"]["rows"]):
        out.append("- In section 4 ε-mode trained more than the optimum for the untrained athlete and less for the "
                   "trained one; \"under-trains\" is not a general description.")
    out.append("- Peak memory is the whole measuring process, not the search alone.")
    return out + [""]


def render(results: dict) -> str:
    """The report as Markdown; a pure function of `results`."""
    parts = (_header(results) + _reproduce(results) + _section1(results) + _section2(results) + _section3(results)
             + _section4(results) + _section5(results) + _closing(results))
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m benchmarks.report", description=__doc__)
    ap.add_argument("--quick", action="store_true", help="small sizes, for checking the generator")
    ap.add_argument("--timeout", type=float, default=None, metavar="S",
                    help="seconds allowed per measurement (default 900)")
    ap.add_argument("--out", default=DEFAULT_OUT, help="Markdown report path")
    ap.add_argument("--json", default=None, metavar="PATH", help="also write the raw results as JSON")
    ap.add_argument("--from-json", default=None, metavar="PATH",
                    help="render results saved earlier with --json instead of measuring (no --quick/--timeout)")
    args = ap.parse_args(argv)
    if args.from_json:
        if args.quick or args.timeout is not None:
            ap.error("--from-json renders saved results; it cannot be combined with --quick or --timeout")
        results = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
    else:
        results = build(args.quick, DEFAULT_TIMEOUT_S if args.timeout is None else args.timeout,
                        progress=lambda msg: print(msg, file=sys.stderr, flush=True))
    out = Path(args.out)
    if not out.is_absolute():
        out = REPO_ROOT / out
    out.write_text(render(results), encoding="utf-8")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
